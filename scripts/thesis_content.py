# -*- coding: utf-8 -*-
"""汇总三部分正文。"""
from thesis_content_a import ABSTRACT, KEYWORDS, SUBTITLE, TITLE
from thesis_content_a import DOC as A
from thesis_content_b import DOC as B
from thesis_content_c import ACK, APPENDIX, REFS
from thesis_content_c import DOC as C

DOC = A + B + C
