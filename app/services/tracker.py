# =============================================================================
# services/tracker.py —— 实时识别的“跨帧去重”跟踪器
#
# 为什么需要：摄像头里同一颗果每一帧都会被检出，直接累加数字会飞涨。
# 做法（IoU + 速度预测 + 贪心匹配）：
#   1. 用上一帧的速度预测这条轨迹这一帧会出现在哪；
#   2. 用重叠率或中心距离把新检测框和已有轨迹配对；
#   3. 配对成功的沿用原 id，配不上的才新建；
#   4. 连续命中 3 帧才“确认”为一个目标，去重数 unique 只统计确认过的。
# 调用方：routes/live.py（按浏览器会话 session 分别计数）。
# =============================================================================
"""轻量目标跟踪：给跨帧的同一个目标分配稳定 ID。

原理（IoU + 速度预测 + 贪心匹配）：
- 每帧先用上一帧速度预测轨迹位置；
- 用 IoU 或归一化中心距离把新检测框和已有轨迹匹配；
- 匹配上的沿用原 ID，匹配不上的才新建 ID；
- 连续命中 >= confirm_hits 的轨迹才计入“唯一数”，减少一闪而过的误检。

重要边界：这是**近似唯一数**，不是人工实测。遮挡、镜头快速移动、目标进出画面
都会导致轨迹断裂（重复计数）或错误合并（漏计）。真正精确的全视频唯一计数
需要更强的跟踪器（如 ByteTrack）或无人机视频地理配准。

调用方：routes/live.py 的 /live/detect（按浏览器会话保存跟踪状态）。
"""
from __future__ import annotations

import threading
import time

# 四个可调参数（改这里就能调灵敏度）：
IOU_THRESHOLD = 0.15       # 预测框与新框的重叠率达到它，就算同一个目标
DISTANCE_THRESHOLD = 0.6   # 或中心距离小于“框尺寸的 0.6 倍”，也算同一个
MAX_MISSES = 5             # 连续 5 帧没匹配上就丢弃这条轨迹（目标离开画面）
CONFIRM_HITS = 3           # 连续命中 3 帧才算“确认目标”，减少一闪而过的误检


# 交并比：两个框重叠面积 ÷ 并集面积，0~1，越大越像同一个目标
def _iou(a, b):
    x1 = max(a["x1"], b["x1"])
    y1 = max(a["y1"], b["y1"])
    x2 = min(a["x2"], b["x2"])
    y2 = min(a["y2"], b["y2"])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(1.0, (a["x2"] - a["x1"]) * (a["y2"] - a["y1"]))
    area_b = max(1.0, (b["x2"] - b["x1"]) * (b["y2"] - b["y1"]))
    return inter / (area_a + area_b - inter)


# 框中心点
def _center(box):
    return ((box["x1"] + box["x2"]) / 2.0, (box["y1"] + box["y2"]) / 2.0)


# 一条轨迹：内部 id、显示 id（确认后才给）、当前框、速度、命中/丢失计数
class _Track:
    __slots__ = ("track_id", "display_id", "box", "vx", "vy", "hits", "misses")

    def __init__(self, track_id, box):
        self.track_id = track_id
        self.display_id = None   # 确认后才分配，页面上显示 #1、#2…
        self.box = {k: float(box[k]) for k in ("x1", "y1", "x2", "y2")}
        self.vx = 0.0
        self.vy = 0.0
        self.hits = 1
        self.misses = 0

    def predicted(self):
        """按当前速度外推下一帧的位置：目标在动，先“猜”它到哪了再匹配。"""
        return {"x1": self.box["x1"] + self.vx, "y1": self.box["y1"] + self.vy,
                "x2": self.box["x2"] + self.vx, "y2": self.box["y2"] + self.vy}


class IouTracker:
    """单路视频/连续帧的轻量跟踪器。"""

    def __init__(self, iou_threshold=IOU_THRESHOLD, distance_threshold=DISTANCE_THRESHOLD,
                 max_misses=MAX_MISSES, confirm_hits=CONFIRM_HITS):
        self.iou_threshold = iou_threshold
        self.distance_threshold = distance_threshold
        self.max_misses = max_misses
        self.confirm_hits = confirm_hits
        self.tracks = []
        self.next_id = 1
        self.confirmed = 0

    def update(self, detections):
        """原地给 detections 写入 track_id，返回 unique/active 统计。
        步骤：预测 → 两两算匹配分 → 贪心配对 → 更新速度/命中 → 清理丢失轨迹 → 新建轨迹。"""
        predictions = [track.predicted() for track in self.tracks]
        pairs = []
        for index, track in enumerate(self.tracks):
            pred = predictions[index]
            pcx, pcy = _center(pred)
            for det_index, det in enumerate(detections):
                overlap = _iou(pred, det)
                cx, cy = _center(det)
                size = max(det["x2"] - det["x1"], det["y2"] - det["y1"], 1.0)  # 用框尺寸归一化距离
                distance = (((cx - pcx) ** 2 + (cy - pcy) ** 2) ** 0.5) / size
                # 两个条件满足其一即可配对：重叠够多，或中心够近
                if overlap >= self.iou_threshold or distance <= self.distance_threshold:
                    # 排序分：IoU 越大越好，距离越远扣分（0.05 是经验权重）
                    pairs.append((overlap - 0.05 * distance, index, det_index))
        pairs.sort(reverse=True)          # 贪心：先配分数最高的

        used_tracks, used_detections = set(), set()
        for _score, track_index, det_index in pairs:
            if track_index in used_tracks or det_index in used_detections:
                continue                  # 一个轨迹/一个框只能配一次
            used_tracks.add(track_index)
            used_detections.add(det_index)
            track = self.tracks[track_index]
            det = detections[det_index]
            old_cx, old_cy = _center(track.box)
            new_cx, new_cy = _center(det)
            # 速度用滑动平均（0.5 旧 + 0.5 新），避免单帧抖动把预测带偏
            track.vx = 0.5 * track.vx + 0.5 * (new_cx - old_cx)
            track.vy = 0.5 * track.vy + 0.5 * (new_cy - old_cy)
            track.box = {k: float(det[k]) for k in ("x1", "y1", "x2", "y2")}
            track.hits += 1
            track.misses = 0
            det["track_id"] = track.track_id
            if track.hits == self.confirm_hits:     # 恰好第 3 帧命中 → 确认为一个“新目标”
                self.confirmed += 1
                track.display_id = self.confirmed   # 页面上显示 #1、#2…
            if track.display_id is not None:
                det["display_id"] = track.display_id

        for index, track in enumerate(self.tracks):
            if index not in used_tracks:
                track.misses += 1                   # 这一帧没匹配上
        self.tracks = [t for t in self.tracks if t.misses <= self.max_misses]  # 丢太久就删

        for det_index, det in enumerate(detections):
            if det_index in used_detections:
                continue                            # 已配对的不再新建
            track = _Track(self.next_id, det)       # 全新的目标
            self.next_id += 1
            self.tracks.append(track)
            det["track_id"] = track.track_id

        return {"unique": self.confirmed, "active": len(self.tracks)}


# 多会话管理：每个浏览器标签页一个 session id，各自独立计数，互不干扰
class TrackerRegistry:
    """按浏览器会话保存跟踪状态，带 TTL 和数量上限。"""

    def __init__(self, ttl=1800, max_sessions=64):
        self.ttl = ttl
        self.max_sessions = max_sessions
        self._items = {}
        self._lock = threading.Lock()

    def _cleanup(self, now):
        """清理过期会话：先按 30 分钟 TTL 删，再按最多 64 个会话兜底淘汰最旧的。
        防止反复刷新页面导致内存里跟踪器越攒越多。"""
        for key, (_tracker, seen) in list(self._items.items()):
            if now - seen > self.ttl:
                self._items.pop(key, None)
        while len(self._items) > self.max_sessions:
            oldest = min(self._items, key=lambda k: self._items[k][1])
            self._items.pop(oldest, None)

    # 取（或新建）某个会话的跟踪器并处理这一帧；reset=True 表示重新开始计数
    def update(self, session, detections, reset=False):
        key = (session or "")[:64]
        now = time.time()
        with self._lock:
            self._cleanup(now)
            entry = self._items.get(key)
            if reset or entry is None:
                tracker = IouTracker()
            else:
                tracker = entry[0]
            self._items[key] = [tracker, now]
            return tracker.update(detections)
