# =============================================================================
# scripts/train_yolo.py —— YOLOv8 训练 / 验证脚本（不参与 Web 运行）
#
# 两条用法：
#   训练：python scripts/train_yolo.py --data datasets/orange_orchard/data.yaml \
#              --model models/yolov8n.pt --epochs 60 --batch 16 --imgsz 640 --name orange_v2
#   只评估：python scripts/train_yolo.py --val-only --weights models/orange_orchard_best.pt
#
# 训练产物在 runs/<name>/：args.yaml（本次参数）、results.csv（每轮指标）、
# weights/best.pt、confusion_matrix.png 等。脚本**不会**自动覆盖 models/ 里的权重，
# 确认新模型更好后再手动复制过去、改 .env 的 MODEL_PATH。
# =============================================================================
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check_dataset(data_yaml):
    """检查数据集并生成一份“绝对路径版”配置。
    为什么需要：Ultralytics 会把相对的 path 解析到它自己的 datasets 目录，
    导致找不到数据；这里先统计图片/标注数量，再把 path 改成绝对路径写出临时 yaml。"""
    import yaml
    cfg = yaml.safe_load(Path(data_yaml).read_text(encoding="utf-8"))
    base = (ROOT / cfg["path"]) if not Path(cfg["path"]).is_absolute() else Path(cfg["path"])
    counts = {}
    for split in ("train", "val"):
        # 统计图片数；labels 目录是靠把 "images" 换成 "labels" 得到的
        imgs = [p for p in (base / cfg[split]).glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
        labels = list((base / cfg[split].replace("images", "labels")).glob("*.txt"))
        counts[split] = (len(imgs), len(labels))
    print("数据集统计（图片数, 标注文件数）：", counts)
    if counts["train"][0] == 0 or counts["val"][0] == 0:      # 空数据集直接退出，别白跑训练
        sys.exit("训练集或验证集为空，请先准备标注数据（见 docs/运维与模型说明.md）")
    # Ultralytics 会把相对 path 解析到其全局 datasets 目录，这里改写为绝对路径
    cfg["path"] = str(base.resolve())
    resolved = ROOT / "runs" / "data_resolved.yaml"          # 写到 runs/ 下，不污染原数据集
    resolved.parent.mkdir(exist_ok=True)
    resolved.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return str(resolved)


def main():
    """解析命令行参数 → 训练（或只评估）→ 用验证集算真实指标并打印。"""
    ap = argparse.ArgumentParser()
    # ---- 数据与模型 ----
    ap.add_argument("--data", default=str(ROOT / "datasets/chenpigan/data.yaml"))
    ap.add_argument("--model", default="yolov8n.pt", help="预训练起点，如 yolov8n.pt / yolov8s.pt")
    # ---- 训练超参数（老师问“参数怎么改”就指这几行） ----
    ap.add_argument("--epochs", type=int, default=100)       # 训练轮次
    ap.add_argument("--imgsz", type=int, default=640)        # 输入分辨率，小目标可调 960
    ap.add_argument("--batch", type=int, default=16)         # 每批张数，显存不够调小
    ap.add_argument("--device", default="")                  # "" 自动 / "0" GPU / "cpu"
    ap.add_argument("--patience", type=int, default=10, help="连续多少轮无提升就早停")
    ap.add_argument("--lr0", type=float, default=0.01, help="初始学习率")
    ap.add_argument("--name", default="chenpigan", help="输出目录名，换实验就换名字，避免覆盖")
    # ---- 只评估模式 ----
    ap.add_argument("--val-only", action="store_true")
    ap.add_argument("--weights", default=str(ROOT / "models/chenpigan_best.pt"))
    args = ap.parse_args()

    from ultralytics import YOLO      # 延迟导入：不训练时不必加载 torch/ultralytics
    data = check_dataset(args.data)
    if args.val_only:
        model = YOLO(args.weights)    # 只评估：直接加载现成权重
    else:
        model = YOLO(args.model)      # 迁移学习：从预训练权重开始
        model.train(data=data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
                    device=args.device or None, patience=args.patience, lr0=args.lr0,
                    project=str(ROOT / "runs"), name=args.name)
        best = Path(model.trainer.best)          # 训练中验证集最好的权重
        print("训练完成，最佳权重：", best)
        model = YOLO(str(best))                   # 用 best 再评估一次
    # 用验证集算真实指标：P / R / mAP50 / mAP50-95，直接打印，不做任何修饰
    m = model.val(data=data, imgsz=args.imgsz, device=args.device or None)
    metrics = {"precision": float(m.box.mp), "recall": float(m.box.mr),
               "mAP50": float(m.box.map50), "mAP50-95": float(m.box.map)}
    print("验证集真实指标：", json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
