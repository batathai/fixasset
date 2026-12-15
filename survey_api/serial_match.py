"""จับคู่ Serial แบบใกล้เคียง (ไม่ใช้ AI — กฎตายตัว ตรวจย้อนกลับได้)

ใช้เมื่อ Serial ที่สาขาพิมพ์ "ไม่ตรงตัว" กับ Register:
  1) confusable  — ต่างกันเฉพาะตัวที่ตาคนอ่านสับสนง่าย (O/0/Q, I/L/1, S/5, B/8, Z/2, G/6)
  2) near        — ต่างกันไม่เกิน MAX_DIST ตัว (ผิดตัว / ขาด / เกิน)
  3) learned     — คู่ที่ HQ เคยกดยืนยันไว้แล้ว (จัดการนอกไฟล์นี้ แล้วส่งเข้ามาเป็น learned_ids)
ผลบอกตำแหน่งที่ต่างกัน (m_idx = ตำแหน่งใน Serial ของ master, s_idx = ตำแหน่งใน Serial ที่สาขาพิมพ์)
เพื่อให้ HQ ไฮไลต์ตัวที่ผิดได้ ทุกอย่างเป็นข้อเสนอให้ HQ ตัดสิน ไม่แก้ Register อัตโนมัติ
"""
from typing import Dict, List, Optional, Set, Tuple

CONFUSABLE = {"O": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"}
MAX_DIST = 2
MIN_LEN = 5          # Serial สั้นกว่านี้ใกล้เคียงกันเองง่ายเกินไป ไม่เดา
KIND_RANK = {"learned": 0, "confusable": 1, "near": 2}


def fold(s: str) -> str:
    return "".join(CONFUSABLE.get(c, c) for c in s)


def align(master: str, store: str) -> Tuple[int, List[int], List[int]]:
    """Levenshtein + backtrace -> (ระยะ, ตำแหน่งที่ต่างใน master, ตำแหน่งที่ต่างใน store)"""
    n, m = len(master), len(store)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if master[i - 1] == store[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    i, j = n, m
    m_idx: List[int] = []
    s_idx: List[int] = []
    while i > 0 or j > 0:
        if i > 0 and j > 0 and master[i - 1] == store[j - 1] and d[i][j] == d[i - 1][j - 1]:
            i, j = i - 1, j - 1
        elif i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + 1:
            m_idx.append(i - 1)
            s_idx.append(j - 1)
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:      # master มีตัวที่สาขาไม่ได้พิมพ์ (ขาด)
            m_idx.append(i - 1)
            i -= 1
        else:                                          # สาขาพิมพ์เกินมา
            s_idx.append(j - 1)
            j -= 1
    return d[n][m], sorted(m_idx), sorted(s_idx)


def analyze(store_serial: str, store_code: str, regs: List[Dict], learned_ids: Optional[Set[int]] = None,
            limit: int = 3) -> List[Dict]:
    """regs: แถวจาก survey_register_v ที่มี asset_id, store_code, asset_code, serial_norm"""
    learned_ids = learned_ids or set()
    out: List[Dict] = []
    s = store_serial
    for r in regs:
        m = r.get("serial_norm") or ""
        if not m or m == s:
            continue
        kind = None
        if r["asset_id"] in learned_ids:
            kind = "learned"
        elif len(m) >= MIN_LEN and len(s) >= MIN_LEN and abs(len(m) - len(s)) <= MAX_DIST:
            if len(m) == len(s) and fold(m) == fold(s):
                kind = "confusable"
            else:
                kind = "near"
        if not kind:
            continue
        dist, m_idx, s_idx = align(m, s)
        if kind == "near" and dist > MAX_DIST:
            continue
        out.append({
            "asset_id": r["asset_id"], "asset_code": r.get("asset_code"), "store_code": r.get("store_code"),
            "serial": m, "kind": kind, "distance": dist, "m_idx": m_idx, "s_idx": s_idx,
            "same_store": r.get("store_code") == store_code,
        })
    out.sort(key=lambda c: (KIND_RANK[c["kind"]], 0 if c["same_store"] else 1, c["distance"], str(c["asset_code"])))
    return out[:limit]
