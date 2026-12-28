import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import requests
from bs4 import BeautifulSoup
import re
import math
from collections import defaultdict, Counter
from itertools import combinations
from datetime import datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

st.set_page_config(
    page_title="Panel Keno V40.5 Mobile (Z25 + V40 + Arena 6 Lift)",
    layout="wide",
)


# =====================================================================
# CZAS PL, PRZERWA NOCNA (23:54 – 06:34) I KONTROLA ŚWIEŻOŚCI
# =====================================================================
NIGHT_START_MIN = 23 * 60 + 54   # 23:54 — ostatnie losowanie dnia
MORNING_START_MIN = 6 * 60 + 34  # 06:34 — pierwsze losowanie nowego dnia
THEO_SINGLE = 20.0 / 70.0


def get_poland_now():
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("Europe/Warsaw"))
        except Exception:
            pass
    return datetime.now()


def parse_time_to_minutes(t_str):
    if not isinstance(t_str, str) or ":" not in t_str:
        return None
    try:
        t_clean = t_str.strip()[-5:]
        h, m = map(int, t_clean.split(":"))
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        return None
    return None


def compute_valid_transitions(df_in):
    """
    Oznacza ważne, ciągłe przejścia T -> T+1.
    Wyklucza przerwę nocną 23:54 -> 06:34, przeskoki dni,
    luki czasowe > 15 min oraz brak ciągłości draw_id.
    """
    n = len(df_in)
    valid = [False] * max(0, n - 1)
    times = [parse_time_to_minutes(str(t)) for t in df_in["draw_time"].tolist()]
    ids = pd.to_numeric(df_in["draw_id"], errors="coerce").to_numpy()

    for t in range(n - 1):
        mt, mn = times[t], times[t + 1]
        if mt is None or mn is None:
            continue
        if not np.isnan(ids[t]) and not np.isnan(ids[t + 1]):
            if int(ids[t + 1] - ids[t]) != 1:
                continue
        if mt >= NIGHT_START_MIN or mt < MORNING_START_MIN or mn < MORNING_START_MIN:
            continue
        diff = mn - mt
        if 1 <= diff <= 15 and mn <= NIGHT_START_MIN:
            valid[t] = True
    return valid


def _format_sec_short(sec_val):
    s = int(abs(round(sec_val)))
    m, r = divmod(s, 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"{h}h {m:02d}m"
    if m > 0:
        return f"{m}m {r:02d}s"
    return f"{r}s"


def _check_draw_freshness(last_time_str, now_override=None):
    """
    Oblicza godzinę kolejnego losowania, dokładne opóźnienie / odliczanie (w sekundach)
    oraz flagę przerwy nocnej (23:54 – 06:34).
    Zwraca: (target_str, delay_min, now_str, is_night_break, countdown_txt)
    """
    now_pl = now_override if now_override is not None else get_poland_now()
    now_str = now_pl.strftime("%H:%M:%S")
    now_min = now_pl.hour * 60 + now_pl.minute
    last_min = parse_time_to_minutes(last_time_str)

    if last_min is None:
        clock_night = (now_min >= NIGHT_START_MIN) or (now_min < MORNING_START_MIN)
        return "T+1", None, now_str, clock_night, ""

    # Po losowaniu 23:54 kolejne jest o 06:34 rano
    if last_min >= NIGHT_START_MIN:
        target_str = "06:34"
        clock_night = (now_min >= NIGHT_START_MIN) or (now_min < MORNING_START_MIN)
        if clock_night:
            target_dt = now_pl.replace(hour=6, minute=34, second=0, microsecond=0)
            if now_min >= NIGHT_START_MIN:
                target_dt += timedelta(days=1)
            rem_sec = (target_dt - now_pl).total_seconds()
            return target_str, None, now_str, True, f"za {_format_sec_short(rem_sec)}"
        target_dt = now_pl.replace(hour=6, minute=34, second=0, microsecond=0)
        delay_sec = (now_pl - target_dt).total_seconds()
        return target_str, delay_sec / 60.0, now_str, False, f"+{_format_sec_short(delay_sec)}"

    t_last = datetime.strptime(f"{last_min // 60:02d}:{last_min % 60:02d}", "%H:%M")
    t_target = t_last + timedelta(minutes=4)
    target_str = t_target.strftime("%H:%M")

    clock_night = (now_min >= NIGHT_START_MIN) or (now_min < MORNING_START_MIN)
    if clock_night:
        return target_str, None, now_str, True, ""

    target_dt = now_pl.replace(hour=t_target.hour, minute=t_target.minute, second=0, microsecond=0)
    diff_sec = (now_pl - target_dt).total_seconds()
    if diff_sec < -12 * 3600:
        target_dt -= timedelta(days=1)
    elif diff_sec > 12 * 3600:
        target_dt += timedelta(days=1)
    delay_sec = (now_pl - target_dt).total_seconds()
    if delay_sec < 0:
        cd_txt = f"za {_format_sec_short(-delay_sec)}"
    else:
        cd_txt = f"+{_format_sec_short(delay_sec)}"
    return target_str, delay_sec / 60.0, now_str, False, cd_txt


# =====================================================================
# POBIERANIE HISTORII Z WYNIKIKENO.PL (DO ~1850 LOSOWAŃ / 10 DNI)
# =====================================================================
@st.cache_data(ttl=25)
def fetch_keno_history(target_draws=1850):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    session = requests.Session()
    session.headers.update(headers)

    records = []
    seen_ids = set()

    urls = ["https://wynikikeno.pl/"]
    now = get_poland_now()
    for days_back in range(0, 10):
        target_date = now - timedelta(days=days_back)
        urls.append(f"https://wynikikeno.pl/losowanie/{target_date.strftime('%d-%m-%Y')}")

    for url in urls:
        if len(records) >= target_draws:
            break
        try:
            resp = session.get(url, timeout=8)
            if resp.status_code != 200:
                continue
            resp.encoding = "utf-8"
            soup = BeautifulSoup(resp.text, "html.parser")

            full_text = soup.get_text(" ", strip=True)
            id_matches = list(re.finditer(r"#\s*(\d{6,8})", full_text))

            for idx_m, match in enumerate(id_matches):
                draw_id = match.group(1)
                if draw_id in seen_ids:
                    continue

                prefix_text = full_text[max(0, match.start() - 40):match.start()]
                time_matches = re.findall(r"\b(\d{1,2}:\d{2})\b", prefix_text)
                draw_time = time_matches[-1] if time_matches else "--:--"

                block_start = match.end()
                block_end = (
                    id_matches[idx_m + 1].start()
                    if (idx_m + 1 < len(id_matches))
                    else min(len(full_text), block_start + 450)
                )
                block_text = full_text[block_start:block_end]

                mnoznik_m = re.search(r"mnożnik\s*[x×✕\*]?\s*\d+", block_text, re.I)
                balls_text = (
                    block_text[mnoznik_m.end():]
                    if mnoznik_m
                    else re.sub(r"\b[x×✕]\s*\d+\b", "", block_text, flags=re.I)
                )
                balls_text = re.sub(r"\b\d{1,2}:\d{2}\b", "", balls_text)
                valid_nums = [int(n) for n in re.findall(r"\b([0-9]{1,2})\b", balls_text) if 1 <= int(n) <= 70]

                unique_nums = []
                for n in valid_nums:
                    if n not in unique_nums:
                        unique_nums.append(n)
                    if len(unique_nums) == 20:
                        break

                if len(unique_nums) == 20:
                    seen_ids.add(draw_id)
                    keno_sorted = sorted(unique_nums)
                    rec = {
                        "draw_id": draw_id,
                        "draw_time": draw_time,
                        "numbers_list": keno_sorted,
                        "numbers_set": set(keno_sorted),
                    }
                    for i in range(20):
                        rec[f"pos_{i+1}"] = keno_sorted[i]
                    records.append(rec)
        except Exception:
            continue

    if records:
        df_out = pd.DataFrame(records)
        df_out["nr_int"] = pd.to_numeric(df_out["draw_id"], errors="coerce")
        df_out = df_out.sort_values(by="nr_int").drop(columns=["nr_int"]).reset_index(drop=True)
        return df_out, f"🟢 Załadowano {len(df_out)} losowań z wynikikeno.pl"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych z wynikikeno.pl."


# =====================================================================
# FUNKCJE POMOCNICZE + JEDNOLITE TABELE HTML POD TELEFON
# =====================================================================
def _get_zone(pos_nr):
    if pos_nr <= 7:
        return 0
    elif pos_nr <= 14:
        return 1
    return 2


def _zone_badge(z_idx):
    return "🔵 Niska" if z_idx == 0 else ("🟡 Środek" if z_idx == 1 else "🟠 Wysoka")


def _analyze_gaps(flags):
    n = len(flags)
    if n == 0:
        return {"hits": 0, "avg_gap": 0.0, "avg_cycle": 0.0, "max_gap": 0, "curr_gap": 0}
    hit_indices = [i for i, f in enumerate(flags) if f]
    max_gap = cur_gap = 0
    for f in flags:
        if not f:
            cur_gap += 1
            if cur_gap > max_gap:
                max_gap = cur_gap
        else:
            cur_gap = 0
    if len(hit_indices) >= 2:
        gaps_between = [hit_indices[j] - hit_indices[j - 1] - 1 for j in range(1, len(hit_indices))]
        avg_gap = sum(gaps_between) / len(gaps_between)
        avg_cycle = n / len(hit_indices)
        curr_gap = (n - 1) - hit_indices[-1]
    elif len(hit_indices) == 1:
        avg_gap = float(max_gap)
        avg_cycle = float(n)
        curr_gap = (n - 1) - hit_indices[0]
    else:
        avg_gap = float(n)
        avg_cycle = float(n)
        curr_gap = n
    return {
        "hits": len(hit_indices), "avg_gap": avg_gap, "avg_cycle": avg_cycle,
        "max_gap": max_gap, "curr_gap": curr_gap,
    }


def render_compact_html_table(
    headers, rows_data, alignments=None, highlight_idx=None,
    theory_indices=None, max_height=None, bold_last=True
):
    """
    Jednolita, responsywna tabela HTML dopasowana do wąskiego ekranu telefonu (360px+).
    Obsługuje opcjonalny scroll z przyklejonym nagłówkiem (`max_height`) oraz wiele wierszy teorii.
    """
    if alignments is None:
        alignments = ["left"] + ["right"] * (len(headers) - 1)
    theory_set = set(theory_indices) if theory_indices is not None else set()

    th_html = "".join(
        f"<th style='padding:6px 4px;text-align:{alignments[i]};color:#ffd166;font-size:10.5px;"
        f"font-weight:800;border-bottom:2px solid #334155;white-space:nowrap;background:#161b26;'>{h}</th>"
        for i, h in enumerate(headers)
    )
    tr_list = []
    for r_idx, row in enumerate(rows_data):
        if r_idx == highlight_idx:
            tr_bg = "background:rgba(0,230,118,0.13);border-left:3px solid #00e676;"
        elif r_idx in theory_set:
            tr_bg = "background:rgba(148,163,184,0.10);border-top:1.5px dashed #475569;border-left:3px solid #94a3b8;"
        else:
            tr_bg = "background:#111520;border-left:3px solid transparent;"

        tds = []
        for c_idx, val in enumerate(row):
            is_last = (c_idx == len(row) - 1)
            fw = "700" if (c_idx == 0 or (bold_last and is_last) or r_idx == highlight_idx) else "400"
            col_clr = "#00e676" if (r_idx == highlight_idx and is_last) else ("#e2e8f0" if c_idx == 0 else "#cbd5e1")
            if r_idx in theory_set:
                col_clr = "#94a3b8"
            tds.append(
                f"<td style='padding:5px 4px;text-align:{alignments[c_idx]};color:{col_clr};"
                f"font-weight:{fw};font-size:11px;white-space:nowrap;'>{val}</td>"
            )
        tr_list.append(f"<tr style='{tr_bg}border-bottom:1px solid #222836;'>{''.join(tds)}</tr>")

    scroll_css = f"max-height:{max_height}px;overflow-y:auto;" if max_height else ""
    thead_css = "position:sticky;top:0;z-index:10;" if max_height else ""
    return (
        f"<div style='width:100%;overflow-x:auto;{scroll_css}border:1px solid #2e3646;"
        f"border-radius:10px;background:#0e1117;margin:5px 0 10px 0;'>"
        f"<table style='width:100%;border-collapse:collapse;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;'>"
        f"<thead style='{thead_css}'><tr>{th_html}</tr></thead>"
        f"<tbody>{''.join(tr_list)}</tbody></table></div>"
    )


# =====================================================================
# SILNIK 1: Z25 TOP-K (CZYSTY RANKING POZYCJI Z V4, ZERO PRZECIEKÓW)
# =====================================================================
def build_z25_scorer(all_lists, all_sets, valid_trans, w_size=25, history_limit=1500):
    n = len(all_lists)
    nums_mat = np.array(all_lists, dtype=np.int32)
    valid_arr = np.array(valid_trans, dtype=bool)
    valid_k = np.where(valid_arr)[0]
    nv = len(valid_k)

    B = np.zeros((n, 70), dtype=np.int32)
    B[np.arange(n)[:, None], nums_mat - 1] = 1

    H_pos = np.zeros((nv, 20), dtype=np.int32)
    App_num = np.zeros((nv, 70), dtype=np.int32)
    Rep_num = np.zeros((nv, 70), dtype=np.int32)
    for vi, k in enumerate(valid_k):
        rn = nums_mat[k]
        nxt_b = B[k + 1]
        App_num[vi, rn - 1] = 1
        hm = nxt_b[rn - 1]
        H_pos[vi] = hm
        Rep_num[vi, rn - 1] = hm

    P_pos = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(H_pos, axis=0)])
    P_app = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(App_num, axis=0)])
    P_rep = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(Rep_num, axis=0)])
    V_pref = np.concatenate([[0], np.cumsum(valid_arr.astype(np.int32))])

    win_steps = max(1, w_size - 1)
    pos_idx = np.arange(20)
    cache = {}

    def score_at_t(t_idx, return_df=False):
        if t_idx in cache and not return_df:
            return cache[t_idx]

        v_pos = int(V_pref[t_idx])
        eff_steps = min(win_steps, v_pos)
        win_hits = P_pos[v_pos] - P_pos[v_pos - eff_steps] if eff_steps > 0 else np.zeros(20, dtype=np.int32)
        last3_hits = P_pos[v_pos] - P_pos[max(0, v_pos - 3)]
        lt_start = max(0, v_pos - history_limit)
        lt_hits = P_pos[v_pos] - P_pos[lt_start]
        lt_len = max(1, v_pos - lt_start)

        app_c = P_app[v_pos] - P_app[lt_start]
        rep_c = P_rep[v_pos] - P_rep[lt_start]
        bayes_rate = (rep_c + 10.0 * THEO_SINGLE) / (app_c + 10.0)

        curr_nums = nums_mat[t_idx]
        ball_bayes = bayes_rate[curr_nums - 1]
        order = np.lexsort((pos_idx, -ball_bayes, -lt_hits, -last3_hits, -win_hits))

        c1_ok = (t_idx >= 1) and valid_trans[t_idx - 1]
        prev1_set = all_sets[t_idx - 1] if c1_ok else set()

        win_ball_freq = [0] * 71
        win_ball_t1_all = [0] * 71
        if return_df:
            w_start = max(0, t_idx - w_size + 1)
            for k_abs in range(w_start, t_idx + 1):
                has_nxt = (k_abs < t_idx) and valid_trans[k_abs]
                nxt_s = all_sets[k_abs + 1] if has_nxt else None
                for b in all_lists[k_abs]:
                    win_ball_freq[b] += 1
                    if nxt_s is not None and b in nxt_s:
                        win_ball_t1_all[b] += 1

        cands = []
        denom_w = max(1, eff_steps)
        for rank_i, p in enumerate(order):
            p = int(p)
            pos_nr = p + 1
            ball = int(curr_nums[p])
            wh = int(win_hits[p])
            l3 = int(last3_hits[p])
            lt_pct = (int(lt_hits[p]) / lt_len) * 100.0
            in_p1 = (ball in prev1_set)
            z_id = _get_zone(pos_nr)
            score_val = round((wh / denom_w) * 100.0 + (l3 * 1.5) + (lt_pct * 0.1), 1)
            cands.append({
                "Rank": f"#{rank_i + 1}",
                "pos_nr": pos_nr,
                "zone": z_id,
                "in_p1": in_p1,
                "Kula": ball,
                "Kula_lbl": f"{'🔴' if in_p1 else '🟢'} {ball:02d}",
                "Poz.": f"P{pos_nr:02d}",
                "Strefa": _zone_badge(z_id),
                "Typ": "🔴 T-1" if in_p1 else "🟢 Świeża",
                "Score": score_val,
                "Status": f"Z{w_size}: {wh}/{denom_w} (3g:{l3})",
            })

        top2 = (cands[0]["Kula"], cands[1]["Kula"])
        res = (cands, top2, win_ball_freq, win_ball_t1_all, set())
        cache[t_idx] = res

        if return_df:
            return pd.DataFrame(cands), win_ball_freq, win_ball_t1_all, set()
        return res

    return score_at_t


# =====================================================================
# SILNIK 2: WSPÓLNY SILNIK V40 (HYBRYDA + PRZERWA NOCNA 23:54 – 06:34)
# =====================================================================
def _apply_selection_v40(sorted_cands, pair_mode="mixed_div"):
    if pair_mode == "raw" or len(sorted_cands) < 5:
        return [dict(item, Rank=f"#{i + 1}") for i, item in enumerate(sorted_cands)]

    selected = []
    used_idx = set()
    zone_cnt = [0, 0, 0]
    red_cnt = 0

    def pick_first(pred_fn):
        for idx, c in enumerate(sorted_cands):
            if idx not in used_idx and pred_fn(c):
                return idx
        return None

    if pair_mode == "fresh_pair":
        idx1 = pick_first(lambda c: not c["in_p1"])
        if idx1 is None:
            idx1 = 0
        c1 = sorted_cands[idx1]
        selected.append(c1); used_idx.add(idx1); zone_cnt[c1["zone"]] += 1
        if c1["in_p1"]:
            red_cnt += 1

        idx2 = pick_first(lambda c: (not c["in_p1"]) and c["zone"] != c1["zone"])
        if idx2 is None:
            idx2 = pick_first(lambda c: not c["in_p1"])
        if idx2 is None:
            idx2 = pick_first(lambda c: True)
        c2 = sorted_cands[idx2]
        selected.append(c2); used_idx.add(idx2); zone_cnt[c2["zone"]] += 1
        if c2["in_p1"]:
            red_cnt += 1
        max_reds_top5 = 1
    else:
        idx1 = 0
        c1 = sorted_cands[idx1]
        selected.append(c1); used_idx.add(idx1); zone_cnt[c1["zone"]] += 1
        if c1["in_p1"]:
            red_cnt += 1

        idx2 = pick_first(lambda c: c["zone"] != c1["zone"] and (red_cnt == 0 or not c["in_p1"]))
        if idx2 is None:
            idx2 = pick_first(lambda c: red_cnt == 0 or not c["in_p1"])
        if idx2 is None:
            idx2 = pick_first(lambda c: c["zone"] != c1["zone"])
        if idx2 is None:
            idx2 = pick_first(lambda c: True)
        c2 = sorted_cands[idx2]
        selected.append(c2); used_idx.add(idx2); zone_cnt[c2["zone"]] += 1
        if c2["in_p1"]:
            red_cnt += 1
        max_reds_top5 = 2

    missing_z = [z for z in (0, 1, 2) if zone_cnt[z] == 0]
    best_rem_sc = max(c["Score"] for i, c in enumerate(sorted_cands) if i not in used_idx)
    idx3 = None
    if missing_z:
        mz = missing_z[0]
        idx3 = pick_first(
            lambda c: c["zone"] == mz
            and (red_cnt < max_reds_top5 or not c["in_p1"] or c["is_super_leader"])
            and c["Score"] >= best_rem_sc - 10.0
        )
    if idx3 is None:
        idx3 = pick_first(lambda c: zone_cnt[c["zone"]] < 2 and (red_cnt < max_reds_top5 or not c["in_p1"] or c["is_super_leader"]))
    if idx3 is None:
        idx3 = pick_first(lambda c: True)
    c3 = sorted_cands[idx3]
    selected.append(c3); used_idx.add(idx3); zone_cnt[c3["zone"]] += 1
    if c3["in_p1"]:
        red_cnt += 1

    while len(selected) < 5:
        idx_n = pick_first(lambda c: zone_cnt[c["zone"]] < 2 and (red_cnt < max_reds_top5 or not c["in_p1"] or c["is_super_leader"]))
        if idx_n is None:
            idx_n = pick_first(lambda c: zone_cnt[c["zone"]] < 2)
        if idx_n is None:
            idx_n = pick_first(lambda c: True)
        cn = sorted_cands[idx_n]
        selected.append(cn); used_idx.add(idx_n); zone_cnt[cn["zone"]] += 1
        if cn["in_p1"]:
            red_cnt += 1

    for idx, c in enumerate(sorted_cands):
        if idx not in used_idx:
            selected.append(c)

    return [dict(item, Rank=f"#{i + 1}") for i, item in enumerate(selected)]


def build_v40_scorer(all_lists, all_sets, valid_trans, w_size, earliest_eval_idx, engine_mode="hybrid", pair_mode="mixed_div"):
    total_draws = len(all_lists)
    blue_eval_len = max(w_size, 12)
    earliest_needed = max(max(w_size, 15) - 1, earliest_eval_idx - max(w_size, 15) - 16)
    min_mode_thr = 3 if w_size >= 12 else 2
    use_blue = (engine_mode == "hybrid")
    node_scale = 0.88 if w_size <= 6 else (0.95 if w_size <= 8 else (0.78 if w_size <= 10 else 0.62))
    base_scale = 0.96 if w_size <= 6 else (1.00 if w_size <= 8 else (1.08 if w_size <= 10 else 1.18))
    local_meta = {}

    for t_i in range(earliest_needed, total_draws):
        w_start = t_i - w_size + 1
        w15_start = max(0, t_i - 14)
        curr_l = all_lists[t_i]
        is_valid_out = (t_i + 1 < total_draws) and valid_trans[t_i]
        next_s = all_sets[t_i + 1] if is_valid_out else set()

        valid_k_w = [k for k in range(w_start, t_i) if valid_trans[k]]
        valid_k_15 = [k for k in range(w15_start, t_i) if valid_trans[k]]
        n_valid_w = max(1, len(valid_k_w))
        n_valid_15 = max(1, len(valid_k_15))

        white_hits_w = [0] * 21
        white_hits_15 = [0] * 21
        pos_modes = {}
        all_modes_set = set()
        pos_rank_tmp = []

        for i in range(1, 21):
            p_idx = i - 1
            rw = sum(1 for k in valid_k_w if all_lists[k][p_idx] in all_sets[k + 1])
            white_hits_w[i] = rw
            white_hits_15[i] = sum(1 for k in valid_k_15 if all_lists[k][p_idx] in all_sets[k + 1])

            cnts = Counter(all_lists[k][p_idx] for k in range(w_start, t_i + 1))
            m_cnt = max(cnts.values())
            m_val = min(k for k, v in cnts.items() if v == m_cnt)
            pos_modes[i] = (m_val, m_cnt)
            if m_cnt >= min_mode_thr:
                all_modes_set.add(m_val)

            if use_blue:
                pos_rank_tmp.append((rw, i, curr_l[p_idx]))

        blue_col_for_pos = {}
        blue_hit_by_col = {}
        if use_blue:
            pos_rank_tmp.sort(key=lambda x: (-x[0], x[1]))
            for r_idx, (_, o_pos, b_val) in enumerate(pos_rank_tmp):
                m_col = r_idx + 1
                blue_col_for_pos[o_pos] = m_col
                blue_hit_by_col[m_col] = (b_val in next_s) if is_valid_out else False

        local_meta[t_i] = {
            "white_hits_w": white_hits_w,
            "white_hits_15": white_hits_15,
            "n_valid_w": n_valid_w,
            "n15_trans": n_valid_15,
            "pos_modes": pos_modes,
            "all_modes_set": all_modes_set,
            "blue_col_for_pos": blue_col_for_pos,
            "blue_hit_by_col": blue_hit_by_col,
        }

    score_cache = {}

    def score_at_t(t_idx, return_df=False):
        if t_idx in score_cache and not return_df:
            return score_cache[t_idx]

        w_start = t_idx - w_size + 1
        curr_nums = all_lists[t_idx]

        c1_ok = (t_idx >= 1) and valid_trans[t_idx - 1]
        c2_ok = c1_ok and (t_idx >= 2) and valid_trans[t_idx - 2]
        c3_ok = c2_ok and (t_idx >= 3) and valid_trans[t_idx - 3]
        prev1_set = all_sets[t_idx - 1] if c1_ok else set()
        prev2_set = all_sets[t_idx - 2] if c2_ok else set()
        prev3_set = all_sets[t_idx - 3] if c3_ok else set()

        meta_now = local_meta[t_idx]
        white_w_now = meta_now["white_hits_w"]
        white_15_now = meta_now["white_hits_15"]
        trans_count = meta_now["n_valid_w"]
        n15_trans_now = meta_now["n15_trans"]
        pos_modes_now = meta_now["pos_modes"]
        all_modes_set_now = meta_now["all_modes_set"]
        blue_col_map = meta_now["blue_col_for_pos"]
        max_w_curr = max(white_w_now[1:]) if total_draws > 1 else 3
        max_w15 = max(white_15_now[1:]) if total_draws > 1 else 5

        sq1 = [False] * 21
        sq2 = [False] * 21
        sq3 = [False] * 21
        if c1_ok:
            s0, l1 = all_sets[t_idx], all_lists[t_idx - 1]
            for p in range(20):
                if l1[p] in s0:
                    sq1[p + 1] = True
        if (t_idx >= 2) and valid_trans[t_idx - 2]:
            s1, l2 = all_sets[t_idx - 1], all_lists[t_idx - 2]
            for p in range(20):
                if l2[p] in s1:
                    sq2[p + 1] = True
        if (t_idx >= 3) and valid_trans[t_idx - 3]:
            s2, l3 = all_sets[t_idx - 2], all_lists[t_idx - 3]
            for p in range(20):
                if l3[p] in s2:
                    sq3[p + 1] = True

        blue_hits = [0] * 21
        blue_r2 = [0] * 21
        blue_steps = 0
        prev1_blue = {}
        prev2_blue = {}
        if use_blue:
            start_b = max(earliest_needed, t_idx - blue_eval_len)
            for b_t in range(start_b, t_idx):
                if not valid_trans[b_t]:
                    continue
                blue_steps += 1
                bmap = local_meta[b_t]["blue_hit_by_col"]
                is_r2 = (b_t >= t_idx - 2)
                for mc in range(1, 21):
                    if bmap.get(mc, False):
                        blue_hits[mc] += 1
                        if is_r2:
                            blue_r2[mc] += 1
            if c1_ok and (t_idx - 1) in local_meta:
                prev1_blue = local_meta[t_idx - 1]["blue_hit_by_col"]
            if (t_idx >= 2) and valid_trans[t_idx - 2] and (t_idx - 2) in local_meta:
                prev2_blue = local_meta[t_idx - 2]["blue_hit_by_col"]

        win_ball_freq = [0] * 71
        win_ball_t1_all = [0] * 71
        win_ball_t1_past = [0] * 71
        for k_abs in range(w_start, t_idx + 1):
            d_l = all_lists[k_abs]
            has_valid_nxt = (k_abs < t_idx) and valid_trans[k_abs]
            nxt_ws = all_sets[k_abs + 1] if has_valid_nxt else None
            is_past_trans = (k_abs < t_idx - 1)
            for b in d_l:
                win_ball_freq[b] += 1
                if nxt_ws is not None and b in nxt_ws:
                    win_ball_t1_all[b] += 1
                    if is_past_trans:
                        win_ball_t1_past[b] += 1

        denom_b = max(1, blue_steps)
        raw_candidates = []

        for p_i in range(20):
            pos_nr = p_i + 1
            ball = curr_nums[p_i]
            z_id = _get_zone(pos_nr)

            pw_hits = white_w_now[pos_nr]
            pw_rate = pw_hits / trans_count
            pw_rel = pw_hits / max(1.0, float(max_w_curr))
            w15_h = white_15_now[pos_nr]
            w15_ratio = w15_h / max(1.0, float(max_w15))

            s_d1, s_d2, s_d3 = sq1[pos_nr], sq2[pos_nr], sq3[pos_nr]
            o_r3 = (1 if s_d1 else 0) + (1 if s_d2 else 0) + (1 if s_d3 else 0)
            s_adj = (pos_nr > 1 and sq1[pos_nr - 1]) or (pos_nr < 20 and sq1[pos_nr + 1])

            bf_win = win_ball_freq[ball]
            bf_rate = bf_win / max(1, w_size)
            bt1_past = win_ball_t1_past[ball]

            in_p1 = (ball in prev1_set)
            in_p2 = (ball in prev2_set)
            in_p3 = (ball in prev3_set)
            streak_len = 1 + (1 if in_p1 else 0) + (1 if (in_p1 and in_p2) else 0) + (1 if (in_p1 and in_p2 and in_p3) else 0)

            mode_ball, mode_cnt = pos_modes_now[pos_nr]
            is_exact_mode = (ball == mode_ball and mode_cnt >= min_mode_thr)
            in_modes = (ball in all_modes_set_now)

            m_col = blue_col_map.get(pos_nr, 0) if use_blue else 0
            b_cnt = blue_hits[m_col] if use_blue else 0
            b_rate = (b_cnt / denom_b) if use_blue else 0.0
            b_u1 = prev1_blue.get(m_col, False) if use_blue else False
            b_u2 = prev2_blue.get(m_col, False) if use_blue else False

            is_super_leader = (
                (use_blue and m_col == 1 and b_rate >= 0.45)
                or ((not in_p1) and bt1_past >= 2 and (in_modes or is_exact_mode))
            )

            if 0.33 <= pw_rate <= 0.65:
                pts_own_w = 22.0 + (pw_rel * 8.0)
            elif pw_rate > 0.65:
                pts_own_w = 23.0 + (pw_rel * 3.0)
            else:
                pts_own_w = (pw_rate / 0.33) * 19.0 + (pw_rel * 3.0)

            pts_w15_anchor = w15_ratio * (11.0 if w_size >= 10 else 9.0)
            pillar_pos = (pts_own_w * base_scale) + pts_w15_anchor

            if use_blue:
                if s_d1 and b_u1:
                    pts_node = 15.5
                elif s_d1:
                    pts_node = 13.5
                elif b_u1:
                    pts_node = 11.5
                elif s_d2 and b_u2:
                    pts_node = 9.5
                elif s_d2 or b_u2:
                    pts_node = 6.5
                elif s_adj:
                    pts_node = 3.0
                else:
                    pts_node = 0.0
                pts_blue = min(18.0, (b_rate / 0.50) * 15.5 + (2.5 if (m_col <= 6 and b_rate >= 0.30) else 0.0))
                pillar_node = max(0.0, (pts_node * node_scale) + pts_blue - (3.5 if (s_d1 and s_d2 and s_d3) else 0.0))
            else:
                if s_d1 and s_d2 and s_d3:
                    pts_node = 13.5
                elif s_d1 and s_d2:
                    pts_node = 18.0
                elif s_d1:
                    pts_node = 17.0
                elif s_d2:
                    pts_node = 11.5
                elif s_d3:
                    pts_node = 7.5
                elif s_adj:
                    pts_node = 4.0
                else:
                    pts_node = 0.0
                pillar_node = (pts_node * node_scale) + min(8.0, o_r3 * 2.6)

            is_overheated = (bf_rate >= 0.80)
            is_long_streak = (streak_len >= 4)
            is_hot_wave = (0.67 < bf_rate < 0.80)
            is_golden_wave = (0.28 <= bf_rate <= 0.67) and (bt1_past >= 1 or bf_win >= 2)

            if is_overheated:
                pts_wave = -5.5; wave_tag = f"🌡️ {bf_win}/{w_size}"
            elif is_long_streak:
                pts_wave = 8.5 if is_super_leader else 6.0
                wave_tag = f"🔥4x ({bf_win}/{w_size})"
            elif is_hot_wave and not in_p1:
                pts_wave = 16.5; wave_tag = f"🔥 {bf_win}/{w_size}"
            elif is_hot_wave and in_p1:
                pts_wave = 10.5; wave_tag = f"🔥 {bf_win}/{w_size}"
            elif is_golden_wave and not in_p1:
                pts_wave = 16.0; wave_tag = f"🎯 {bf_win}/{w_size}"
            elif is_golden_wave and in_p1:
                pts_wave = 13.0; wave_tag = f"🎯 {bf_win}/{w_size}"
            elif not in_p1 and (s_d1 or pw_rate >= 0.40):
                pts_wave = 13.5; wave_tag = "Mocna Poz."
            elif in_p1 and (s_d1 or pw_rate >= 0.40):
                pts_wave = 10.5; wave_tag = "Mocna Poz."
            elif 0.20 <= bf_rate <= 0.67:
                pts_wave = 9.5 if not in_p1 else 7.5
                wave_tag = f"⚖️ {bf_win}/{w_size}"
            else:
                pts_wave = 6.0; wave_tag = f"🌱 {bf_win}/{w_size}"

            pts_rep = min(9.5, bt1_past * 3.5 + (1.0 if (in_p1 and bt1_past >= 1) else 0.0))
            pts_mode = 3.5 if is_exact_mode else (2.0 if in_modes else 0.0)
            pillar_ball = pts_wave + pts_rep + pts_mode

            cold_adj = 0.0
            if not is_super_leader:
                if o_r3 == 0 and (not use_blue or blue_r2[m_col] == 0):
                    cold_adj -= 6.5
                if w15_h <= 1 and n15_trans_now >= 12 and not s_d1:
                    cold_adj -= 5.0

            raw_total = (pillar_pos * (0.82 if use_blue else 0.90)) + pillar_node + pillar_ball + cold_adj
            final_score = round(min(98.0, max(5.0, raw_total)), 1)

            if is_super_leader:
                verdict_str = "🛡️ Super-Lider"
            elif is_overheated:
                verdict_str = "🌡️ Przegrzana"
            elif is_golden_wave and (s_d1 or (use_blue and b_u1)):
                verdict_str = "💎 Złota+Kw."
            elif use_blue and b_rate >= 0.40:
                verdict_str = f"🟦 M.{m_col:02d} ({b_cnt}/{blue_steps})"
            elif s_d1:
                verdict_str = f"⬜ Kw. P{pos_nr:02d}"
            elif cold_adj <= -6.5:
                verdict_str = "❄️ Uśpiona"
            else:
                verdict_str = wave_tag

            pos_label = f"P{pos_nr:02d}" if not use_blue else f"P{pos_nr:02d}|M.{m_col:02d}"
            kula_badge = f"{'🔴' if in_p1 else '🟢'} {ball:02d}"
            raw_candidates.append({
                "pos_nr": pos_nr, "zone": z_id, "in_p1": in_p1, "blue_m": m_col,
                "w15_hits": w15_h, "pw_pct": round(pw_rate * 100.0, 1), "b_pct": round(b_rate * 100.0, 1),
                "is_overheated": 1 if is_overheated else 0, "bt1_past": bt1_past,
                "is_super_leader": is_super_leader,
                "Kula": ball, "Kula_lbl": kula_badge, "Poz.": pos_label,
                "Strefa": _zone_badge(z_id),
                "Typ": "🔴 T-1" if in_p1 else "🟢 Świeża",
                "Score": final_score, "Status": verdict_str,
            })

        raw_candidates.sort(key=lambda x: (-x["Score"], x["is_overheated"], x["in_p1"], -x["pw_pct"], -x["b_pct"]))
        raw_top2_balls = (int(raw_candidates[0]["Kula"]), int(raw_candidates[1]["Kula"]))
        final_cands = _apply_selection_v40(raw_candidates, pair_mode=pair_mode)

        res = (final_cands, raw_top2_balls, win_ball_freq, win_ball_t1_all, all_modes_set_now)
        score_cache[t_idx] = res

        if return_df:
            df_c = pd.DataFrame(final_cands)
            cols = ["Rank"] + [c for c in df_c.columns if c != "Rank"]
            return df_c[cols], win_ball_freq, win_ball_t1_all, all_modes_set_now
        return res

    return score_at_t


def build_recent_draws_html(df_slice):
    """Tabela 1 (powtórki T -> T+1) z pominięciem przerw nocnych 23:54 -> 06:34."""
    win_valid = compute_valid_transitions(df_slice)
    total_rows = len(df_slice)
    hdr = "".join([
        f"<th style='padding:5px 2px;text-align:center;color:#4da6ff;font-size:11px;border-right:1px solid #2a2e39;'>{i}</th>"
        for i in range(1, 21)
    ])
    rows = []
    for idx in range(total_rows - 1, -1, -1):
        row = df_slice.iloc[idx]
        nxt_set = df_slice.iloc[idx + 1]["numbers_set"] if (idx + 1 < total_rows and win_valid[idx]) else set()
        prv_set = df_slice.iloc[idx - 1]["numbers_set"] if (idx - 1 >= 0 and win_valid[idx - 1]) else set()
        cells = []
        for n in row["numbers_list"]:
            is_s, is_h = (n in nxt_set), (n in prv_set)
            if is_s and is_h:
                c = (
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;"
                    f"border:2px solid #fff;border-radius:4px;box-sizing:border-box;'>"
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;"
                    f"border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.3);color:#ff5555;font-weight:bold;font-size:10px;'>{n:02d}</span></span>"
                )
            elif is_s:
                c = f"<span style='display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;border:2px solid #fff;border-radius:4px;background:rgba(255,255,255,0.08);color:#fff;font-weight:bold;font-size:10px;'>{n:02d}</span>"
            elif is_h:
                c = f"<span style='display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.25);color:#ff5555;font-weight:bold;font-size:10px;'>{n:02d}</span>"
            else:
                c = f"<span style='color:#a8b0c0;font-size:10px;'>{n:02d}</span>"
            cells.append(f"<td style='padding:3px 2px;text-align:center;border-right:1px solid #232731;'>{c}</td>")
        rows.append(
            f"<tr style='border-bottom:1px solid #262a34;'>"
            f"<td style='padding:4px 5px;color:#fff;font-weight:bold;white-space:nowrap;font-size:10.5px;'>{row['draw_id']}</td>"
            f"<td style='padding:4px 4px;color:#9da3af;white-space:nowrap;font-size:10.5px;'>{row['draw_time']}</td>"
            f"{''.join(cells)}</tr>"
        )
        if idx > 0 and not win_valid[idx - 1]:
            rows.append(
                "<tr><td colspan='22' style='padding:4px 8px;background:#1a1e2e;color:#93c5fd;font-size:10px;text-align:center;border-bottom:1px solid #334155;'>"
                "🌙 Przerwa nocna (23:54 ➔ 06:34) lub luka — przejście pominięte"
                "</td></tr>"
            )
    return f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#0e1117;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}}
    .wrap{{max-height:520px;overflow:auto;border:1px solid #333945;border-radius:8px;}}
    table{{width:100%;border-collapse:collapse;}}
    thead{{position:sticky;top:0;background:#161922;z-index:10;border-bottom:2px solid #334155;}}
    th{{padding:6px 4px;text-align:left;color:#e6e6e6;font-size:11px;}}
    </style></head><body><div class="wrap"><table><thead><tr>
    <th style="width:66px;">Nr</th><th style="width:44px;">Czas</th>{hdr}
    </tr></thead><tbody>{''.join(rows)}</tbody></table></div></body></html>
    """


# =====================================================================
# ZAKŁADKA 1: DECYZJA V40.5 (KARTA NA SAMEJ GÓRZE + PRZEŁĄCZNIK ODSTĘPÓW)
# =====================================================================
def render_prediction_algorithm(df_full, valid_trans, shared_o7_live, shared_z25, shared_warmup, hist_opt):
    all_windows = [5, 6, 7, 8, 9, 10, 12, 15]
    core_windows = [5, 6, 7, 8, 9]
    short_windows = [5, 6, 7, 8]
    eval_long = 30
    eval_short = 10

    all_lists = df_full["numbers_list"].tolist()
    all_sets = df_full["numbers_set"].tolist()
    all_ids = df_full["draw_id"].tolist()
    all_times = df_full["draw_time"].tolist()
    total_draws = len(df_full)
    latest_idx = total_draws - 1

    last_draw_id = int(all_ids[latest_idx])
    target_draw_id = last_draw_id + 1
    last_time_str = str(all_times[latest_idx]).strip()
    target_time_str, _, _, is_night_now, _ = _check_draw_freshness(last_time_str)

    # Odczyt bieżących ustawień ze session_state (widgety renderujemy POD Kartą Decyzyjną!)
    quick_engine_map = {
        "🎯 Z25 Top-K": "z25",
        "📌 V40 O.7": "pin_7",
        "🔄 V40 A.5–8": "auto_5_8",
        "⚙️ Własny": "custom",
    }
    mode_map = {
        "🔄 Hybryda (Tabela 1 + Niebieska 🟦)": "hybrid",
        "⬜ Bez Tabeli Niebieskiej": "no_blue",
    }
    pair_filter_map = {
        "🛡️ Mieszana (2 strefy, max 1 🔴)": "mixed_div",
        "📋 Surowy Ranking": "raw",
        "🟢 Czyste Świeże (#1+#2 bez 🔴)": "fresh_pair",
    }
    custom_win_map = {
        "📌 Stałe Okno 7": "pin_7",
        "📌 Stałe Okno 9": "pin_9",
        "🎯 Auto (5–9)": "auto_5_9",
        "🎯 Auto (5–8)": "auto_5_8",
    }

    quick_lbl_val = st.session_state.get("v405_quick_engine", "🎯 Z25 Top-K")
    mode_lbl_val = st.session_state.get("v405_engine_mode", "🔄 Hybryda (Tabela 1 + Niebieska 🟦)")
    pf_lbl_val = st.session_state.get("v405_pair_filter", "🛡️ Mieszana (2 strefy, max 1 🔴)")
    cwin_lbl_val = st.session_state.get("v405_custom_win", "📌 Stałe Okno 7")

    quick_mode = quick_engine_map.get(quick_lbl_val, "z25")
    active_mode = mode_map.get(mode_lbl_val, "hybrid")
    active_pf = pair_filter_map.get(pf_lbl_val, "mixed_div")
    leader_mode = custom_win_map.get(cwin_lbl_val, "pin_7") if quick_mode == "custom" else quick_mode

    is_z25 = (leader_mode == "z25")
    is_no_blue = (active_mode == "no_blue")
    pf_short = "🛡️ MIESZANA" if active_pf == "mixed_div" else ("📋 SUROWY" if active_pf == "raw" else "🟢 ŚWIEŻA")
    mode_tag = "🎯 CZYSTY TOP-K (24 ciągłe)" if is_z25 else (("⬜ BEZ NIEB." if is_no_blue else "🔄 HYBRYDA") + f" | {pf_short}")

    curr_cfg_sig = f"{active_mode}|{active_pf}|{total_draws}|{hist_opt}"
    if st.session_state.get("v405_last_sig") != curr_cfg_sig:
        for k_del in ["v405_sim_msg", "v405_sim_html", "v405_sim_pln"]:
            st.session_state.pop(k_del, None)
        st.session_state["v405_last_sig"] = curr_cfg_sig

    def calc_top3_power(t3_chron, ph_chron):
        n_w = max(1, len(t3_chron))
        hits_2p_30 = sum(1 for x in t3_chron if x >= 2)
        hits_3z3_30 = sum(1 for x in t3_chron if x == 3)
        ball3_pct = (sum(t3_chron) / (n_w * 3.0)) * 100.0
        p_both_30 = sum(1 for x in ph_chron if x == 2)
        rec10_2p = sum(1 for x in t3_chron[-eval_short:] if x >= 2)
        rec5_any = sum(1 for x in t3_chron[-5:] if x >= 1)
        return (
            (ball3_pct * 2.2)
            + ((hits_2p_30 / n_w) * 48.0)
            + (hits_3z3_30 * 4.5)
            + (p_both_30 * 2.5)
            + (rec10_2p * 1.6)
            + (rec5_any * 0.6)
        )

    valid_indices_all = [t for t in range(35, latest_idx) if valid_trans[t]]
    recent30_valid = valid_indices_all[-eval_long:]
    live_earliest = min(recent30_valid[0], max(35, latest_idx - 45)) if recent30_valid else max(35, latest_idx - 45)

    win_scorers = {}
    win_summary = {}
    consensus_cnt = defaultdict(int)

    for w_val in all_windows:
        if (
            w_val == 7 and active_mode == "hybrid" and active_pf == "mixed_div"
            and shared_o7_live is not None and live_earliest >= max(35, latest_idx - 45)
        ):
            sc = shared_o7_live
        else:
            sc = build_v40_scorer(
                all_lists, all_sets, valid_trans, w_val, live_earliest,
                engine_mode=active_mode, pair_mode=active_pf
            )
        win_scorers[w_val] = sc
        cands_now, _, _, _, _ = sc(latest_idx, return_df=False)
        t5_now = cands_now[:5]

        for r_k in t5_now[:3]:
            consensus_cnt[int(r_k["Kula"])] += 1

        t3_chron, ph_chron = [], []
        p_any_30 = p_both_30 = 0
        for t_s in recent30_valid:
            cands_s, _, _, _, _ = sc(t_s, return_df=False)
            nxt = all_sets[t_s + 1]
            hf = [cands_s[k]["Kula"] in nxt for k in range(3)]
            t3_chron.append(sum(1 for x in hf if x))
            ph = (1 if hf[0] else 0) + (1 if hf[1] else 0)
            ph_chron.append(ph)
            if ph >= 1:
                p_any_30 += 1
            if ph == 2:
                p_both_30 += 1

        g3_30 = _analyze_gaps([x >= 2 for x in t3_chron])
        hits_3z3_30 = sum(1 for x in t3_chron if x == 3)
        n_r30 = max(1, len(t3_chron))
        win_summary[w_val] = {
            "w_val": w_val, "power": calc_top3_power(t3_chron, ph_chron),
            "n_r30": n_r30, "p_any_30": p_any_30, "p_both_30": p_both_30,
            "top3_2p_30": g3_30["hits"], "top3_3z3_30": hits_3z3_30,
            "top3_cycle_30": g3_30["avg_cycle"], "top3_max_30": g3_30["max_gap"], "top3_curr_30": g3_30["curr_gap"],
            "b1": int(t5_now[0]["Kula"]), "b2": int(t5_now[1]["Kula"]), "b3": int(t5_now[2]["Kula"]),
            "p1": int(t5_now[0]["pos_nr"]), "p2": int(t5_now[1]["pos_nr"]), "p3": int(t5_now[2]["pos_nr"]),
            "z1": t5_now[0]["Strefa"], "z2": t5_now[1]["Strefa"], "z3": t5_now[2]["Strefa"],
            "t1_lbl": t5_now[0]["Typ"], "t2_lbl": t5_now[1]["Typ"], "t3_lbl": t5_now[2]["Typ"],
        }

    # Statystyki 30g dla Z25 Top-K
    cands_z25_now, _, _, _, _ = shared_z25(latest_idx, return_df=False)
    for r_k in cands_z25_now[:3]:
        consensus_cnt[int(r_k["Kula"])] += 1
    z25_t3, z25_ph = [], []
    z25_any30 = z25_both30 = 0
    for t_s in recent30_valid:
        cs_z, _, _, _, _ = shared_z25(t_s, return_df=False)
        nxt = all_sets[t_s + 1]
        hf = [cs_z[k]["Kula"] in nxt for k in range(3)]
        z25_t3.append(sum(1 for x in hf if x))
        ph = (1 if hf[0] else 0) + (1 if hf[1] else 0)
        z25_ph.append(ph)
        if ph >= 1:
            z25_any30 += 1
        if ph == 2:
            z25_both30 += 1
    g3_z25 = _analyze_gaps([x >= 2 for x in z25_t3])
    n_r30_z = max(1, len(z25_t3))
    z25_summary = {
        "w_val": 25, "power": calc_top3_power(z25_t3, z25_ph),
        "n_r30": n_r30_z, "p_any_30": z25_any30, "p_both_30": z25_both30,
        "top3_2p_30": g3_z25["hits"], "top3_3z3_30": sum(1 for x in z25_t3 if x == 3),
        "top3_cycle_30": g3_z25["avg_cycle"], "top3_max_30": g3_z25["max_gap"], "top3_curr_30": g3_z25["curr_gap"],
        "b1": int(cands_z25_now[0]["Kula"]), "b2": int(cands_z25_now[1]["Kula"]), "b3": int(cands_z25_now[2]["Kula"]),
        "p1": int(cands_z25_now[0]["pos_nr"]), "p2": int(cands_z25_now[1]["pos_nr"]), "p3": int(cands_z25_now[2]["pos_nr"]),
        "z1": cands_z25_now[0]["Strefa"], "z2": cands_z25_now[1]["Strefa"], "z3": cands_z25_now[2]["Strefa"],
        "t1_lbl": cands_z25_now[0]["Typ"], "t2_lbl": cands_z25_now[1]["Typ"], "t3_lbl": cands_z25_now[2]["Typ"],
    }

    ranked_all = sorted(all_windows, key=lambda w: win_summary[w]["power"], reverse=True)
    ranked_core = sorted(core_windows, key=lambda w: win_summary[w]["power"], reverse=True)
    ranked_short = sorted(short_windows, key=lambda w: win_summary[w]["power"], reverse=True)

    if is_z25:
        best_win = 25; active_name = "Z25 Top-K"; src_badge = "🎯 Z25 TOP-K"
        w1 = z25_summary; det_scorer_live = shared_z25
    elif leader_mode == "pin_7":
        best_win = 7; active_name = "Okno 7"; src_badge = "📌 STAŁE OKNO 7"
        w1 = win_summary[7]; det_scorer_live = win_scorers[7]
    elif leader_mode == "pin_9":
        best_win = 9; active_name = "Okno 9"; src_badge = "📌 STAŁE OKNO 9"
        w1 = win_summary[9]; det_scorer_live = win_scorers[9]
    elif leader_mode == "auto_5_9":
        best_win = ranked_core[0]; active_name = f"Okno {best_win}"; src_badge = f"🎯 AUTO (5–9) ➔ O.{best_win}"
        w1 = win_summary[best_win]; det_scorer_live = win_scorers[best_win]
    else:
        best_win = ranked_short[0]; active_name = f"Okno {best_win}"; src_badge = f"🎯 AUTO (5–8) ➔ O.{best_win}"
        w1 = win_summary[best_win]; det_scorer_live = win_scorers[best_win]

    b1, b2, b3 = w1["b1"], w1["b2"], w1["b3"]
    pairs_3 = [tuple(sorted(pr)) for pr in combinations([b1, b2, b3], 2)]
    c1, c2, c3 = consensus_cnt[b1], consensus_cnt[b2], consensus_cnt[b3]

    # -----------------------------------------------------------------
    # 1. KARTA DECYZYJNA — OD RAZU NA SAMEJ GÓRZE ZAKŁADKI!
    # -----------------------------------------------------------------
    n_r30 = w1["n_r30"]
    cycle_txt = f"co ~{w1['top3_cycle_30']:.1f}g" if w1["top3_2p_30"] > 0 else f"brak w {n_r30}g"
    pairs_html = " &nbsp; ".join(
        f"<span style='display:inline-block; background:#e63946; color:#fff; font-weight:900; font-size:15.5px; "
        f"padding:3px 9px; border-radius:8px; border:2px solid #ffd166;'>{a:02d} + {b:02d}</span>"
        for a, b in pairs_3
    )
    night_chip = " 🌙" if is_night_now else ""
    border_main = "#00b4d8" if is_z25 else "#ffd166"

    decision_card_html = (
        f"<div style='background:linear-gradient(135deg, rgba(13,44,34,0.98) 0%, rgba(10,25,44,0.99) 100%);"
        f" border:2.5px solid {border_main}; border-radius:14px; padding:11px 12px; margin-bottom:10px; font-family:sans-serif;'>"
        f"<div style='display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:5px;"
        f" background:rgba(0,0,0,0.52); border:1.5px solid #00e676; border-radius:9px; padding:6px 10px; margin-bottom:9px;'>"
        f"<div style='font-size:13.5px; font-weight:900; color:#00e676;'>"
        f"🎯 ZAGRAJ NA: <span style='color:#fff; background:#e63946; padding:2px 8px; border-radius:6px; font-size:15px;'>#{target_draw_id} ({target_time_str})</span>{night_chip}"
        f"</div>"
        f"<div style='font-size:10.5px; color:#ffd166; font-weight:bold;'>{src_badge} | {mode_tag}</div>"
        f"</div>"
        f"<div style='background:rgba(0,0,0,0.58); border:2px solid #00e676; border-radius:11px; padding:9px 10px; margin-bottom:9px;'>"
        f"<div style='font-size:11.5px; color:#00e676; font-weight:900; margin-bottom:7px;'>👑 TRÓJKA NA #{target_draw_id} (1 kupon 3 licz. lub 3 pary):</div>"
        f"<div style='display:flex; justify-content:space-around; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:8px;'>"
        f"<div style='text-align:center;'>"
        f"<div style='font-size:30px; font-weight:900; color:#fff; background:#e63946; padding:2px 14px; border-radius:9px; border:2.5px solid #ffd166;'>{b1:02d}</div>"
        f"<div style='font-size:10px; color:#ffd166; margin-top:3px;'>#1 • P{w1['p1']:02d} • {w1['z1']}<br>{w1['t1_lbl']} ({c1}/9)</div>"
        f"</div>"
        f"<div style='text-align:center;'>"
        f"<div style='font-size:30px; font-weight:900; color:#fff; background:#e63946; padding:2px 14px; border-radius:9px; border:2.5px solid #ffd166;'>{b2:02d}</div>"
        f"<div style='font-size:10px; color:#ffd166; margin-top:3px;'>#2 • P{w1['p2']:02d} • {w1['z2']}<br>{w1['t2_lbl']} ({c2}/9)</div>"
        f"</div>"
        f"<div style='text-align:center;'>"
        f"<div style='font-size:30px; font-weight:900; color:#fff; background:#0077b6; padding:2px 14px; border-radius:9px; border:2.5px solid #00e676;'>{b3:02d}</div>"
        f"<div style='font-size:10px; color:#b9f6ca; margin-top:3px;'>#3 • P{w1['p3']:02d} • {w1['z3']}<br>{w1['t3_lbl']} ({c3}/9)</div>"
        f"</div>"
        f"</div>"
        f"<div style='text-align:center; line-height:30px;'>{pairs_html}</div>"
        f"</div>"
        f"<div style='background:rgba(0,0,0,0.42); border:1.5px solid #3c485e; border-radius:10px; padding:7px 10px; font-size:11.5px; color:#fff; line-height:1.6;'>"
        f"<b style='color:#90e0ef;'>📊 {active_name} (ost. {n_r30}g):</b> "
        f"2+/3: <b style='color:#00e676;'>{w1['top3_2p_30']}/{n_r30} ({w1['top3_2p_30']/n_r30*100:.0f}%)</b> | "
        f"3/3: <b style='color:#ffd166;'>{w1['top3_3z3_30']}x</b> | "
        f"Rytm: <b>{cycle_txt}</b> | MAX: <b>{w1['top3_max_30']}g</b> | Ter.: <b>{w1['top3_curr_30']}g</b><br>"
        f"🪙 1 Para: <b style='color:#ffd166;'>{b1:02d} + {b2:02d}</b> <span style='color:#9da3af;'>({n_r30}g: min.1: {w1['p_any_30']}/{n_r30}, 2/2: {w1['p_both_30']}x)</span>"
        f"</div>"
        f"</div>"
    )
    st.markdown(decision_card_html, unsafe_allow_html=True)

    # -----------------------------------------------------------------
    # 2. PRZEŁĄCZNIK SILNIKA I ZWINIĘTE USTAWIENIA POD KARTĄ
    # -----------------------------------------------------------------
    st.radio(
        "Silnik karty decyzyjnej:",
        options=list(quick_engine_map.keys()),
        index=0,
        horizontal=True,
        key="v405_quick_engine",
    )

    with st.expander("⚙️ Zaawansowane ustawienia silnika V40", expanded=False):
        st.radio("🎛️ Tryb V40:", options=list(mode_map.keys()), index=0, horizontal=True, key="v405_engine_mode")
        st.radio("🎯 Filtr rankingu V40:", options=list(pair_filter_map.keys()), index=0, horizontal=True, key="v405_pair_filter")
        st.radio("🏆 Okno (dla trybu Własny):", options=list(custom_win_map.keys()), index=0, horizontal=True, key="v405_custom_win")

    # -----------------------------------------------------------------
    # 3. WERYFIKACJA CAŁEJ BAZY (Z OBIEMA LINIAMI TEORII: 3p ORAZ 1p!)
    # -----------------------------------------------------------------
    valid_eval_all = [t for t in range(shared_warmup, latest_idx) if valid_trans[t]]
    ab_max = len(valid_eval_all)

    with st.expander(f"⚡ Weryfikacja Z25 vs V40 na całej bazie ({ab_max} ciągłych gier)", expanded=False):
        if st.button(f"⚡ Zweryfikuj Z25 i V40 ({ab_max} gier)", type="primary", use_container_width=True, key="v405_btn_sim"):
            prog_f = st.progress(0, text=f"Przeliczam Z25 oraz okna 5–9 na {ab_max} ciągłych grach...")
            valid_pre = [t for t in range(35, shared_warmup) if valid_trans[t]][-eval_long:]
            sim_valid_seq = valid_pre + valid_eval_all
            base_t = sim_valid_seq[0]

            sim_scorers = {}
            for i_w, wv in enumerate(core_windows):
                sim_scorers[wv] = build_v40_scorer(
                    all_lists, all_sets, valid_trans, wv, base_t,
                    engine_mode=active_mode, pair_mode=active_pf
                )
                prog_f.progress(0.08 * (i_w + 1))

            seq_len = len(sim_valid_seq)
            hist_t3 = {w: [0] * seq_len for w in core_windows}
            hist_ph = {w: [0] * seq_len for w in core_windows}
            hist_b4 = {w: [None] * seq_len for w in core_windows}

            for i_w, wv in enumerate(core_windows):
                sc_w = sim_scorers[wv]
                for idx_h, t_c in enumerate(sim_valid_seq):
                    cands_c, _, _, _, _ = sc_w(t_c, return_df=False)
                    b4 = [int(cands_c[k]["Kula"]) for k in range(4)]
                    hist_b4[wv][idx_h] = b4
                    nxt = all_sets[t_c + 1]
                    hist_t3[wv][idx_h] = sum(1 for b in b4[:3] if b in nxt)
                    hist_ph[wv][idx_h] = (1 if b4[0] in nxt else 0) + (1 if b4[1] in nxt else 0)
                prog_f.progress(0.40 + 0.08 * (i_w + 1))

            strat_defs = [
                ("z25_t3", "🎯 Z25 (3p)"),
                ("z25_1p", "🎯 Z25 (1p)"),
                ("o7_t3", "📌 O.7 (3p)"),
                ("o9_t3", "📌 O.9 (3p)"),
                ("auto58_t3", "🔄 A.5-8 (3p)"),
                ("auto59_t3", "🔄 A.5-9 (3p)"),
                ("auto59_t4", "🔥 A.5-9 (6p)"),
                ("o7_1p", "🪙 O.7 (1p)"),
            ]
            s_flags = {k: [] for k, _ in strat_defs}
            s_3plus = {k: 0 for k, _ in strat_defs}
            s_pairs_tot = {k: 0 for k, _ in strat_defs}
            s_pair_wins = {k: 0 for k, _ in strat_defs}
            s_exact2of3 = {k: 0 for k, _ in strat_defs}

            pre_len = len(valid_pre)
            for ci in range(ab_max):
                idx_h = pre_len + ci
                t_c = sim_valid_seq[idx_h]
                nxt = all_sets[t_c + 1]

                w_from = max(0, idx_h - eval_long)
                best_59 = max(core_windows, key=lambda w: calc_top3_power(hist_t3[w][w_from:idx_h], hist_ph[w][w_from:idx_h]))
                best_58 = max(short_windows, key=lambda w: calc_top3_power(hist_t3[w][w_from:idx_h], hist_ph[w][w_from:idx_h]))

                b59, b58, b7, b9 = hist_b4[best_59][idx_h], hist_b4[best_58][idx_h], hist_b4[7][idx_h], hist_b4[9][idx_h]
                c_z25, _, _, _, _ = shared_z25(t_c, return_df=False)
                bz25 = [int(c_z25[k]["Kula"]) for k in range(3)]

                p_sets = {
                    "z25_t3": [tuple(sorted(pr)) for pr in combinations(bz25[:3], 2)],
                    "z25_1p": [tuple(sorted((bz25[0], bz25[1])))],
                    "o7_t3": [tuple(sorted(pr)) for pr in combinations(b7[:3], 2)],
                    "o9_t3": [tuple(sorted(pr)) for pr in combinations(b9[:3], 2)],
                    "auto58_t3": [tuple(sorted(pr)) for pr in combinations(b58[:3], 2)],
                    "auto59_t3": [tuple(sorted(pr)) for pr in combinations(b59[:3], 2)],
                    "auto59_t4": [tuple(sorted(pr)) for pr in combinations(b59[:4], 2)],
                    "o7_1p": [tuple(sorted((b7[0], b7[1])))],
                }
                for sk, _ in strat_defs:
                    plist = p_sets[sk]
                    s_pairs_tot[sk] += len(plist)
                    wh = sum(1 for a, b in plist if (a in nxt and b in nxt))
                    s_pair_wins[sk] += wh
                    s_flags[sk].append(wh >= 1)
                    if wh >= 3:
                        s_3plus[sk] += 1
                    elif wh == 1 and len(plist) == 3:
                        s_exact2of3[sk] += 1
                if ci % 200 == 0:
                    prog_f.progress(min(0.99, 0.80 + 0.19 * (ci / max(1, ab_max))))
            prog_f.progress(1.0)
            prog_f.empty()

            raw_effs = []
            tbl_rows = []
            best_all = None
            best_3p = None
            best_1p = None

            for sk, lbl in strat_defs:
                g = _analyze_gaps(s_flags[sk])
                eff = (s_pair_wins[sk] / max(1, s_pairs_tot[sk])) * 100.0
                raw_effs.append(eff)
                rec_info = (sk, lbl, g, s_3plus[sk], eff, s_pair_wins[sk], s_pairs_tot[sk], s_exact2of3[sk])
                if best_all is None or eff > best_all[4]:
                    best_all = rec_info
                if sk in ("z25_t3", "o7_t3", "o9_t3", "auto58_t3", "auto59_t3"):
                    if best_3p is None or eff > best_3p[4]:
                        best_3p = rec_info
                if sk in ("z25_1p", "o7_1p"):
                    if best_1p is None or eff > best_1p[4]:
                        best_1p = rec_info

                tbl_rows.append([
                    lbl,
                    f"{g['hits']} ({g['hits']/max(1, ab_max)*100:.1f}%)",
                    f"{s_3plus[sk]}x" if sk not in ("o7_1p", "z25_1p") else "—",
                    f"{g['avg_gap']:.1f}/{g['max_gap']}",
                    f"{eff:.2f}%",
                ])

            best_idx = int(np.argmax(raw_effs))
            t3_idx = len(tbl_rows)
            tbl_rows.append([
                "🎲 Teoria (3p)",
                f"~{ab_max*0.1944:.0f} (19.4%)",
                f"~{ab_max*0.0208:.0f}x",
                "4.1/~23",
                "7.87%",
            ])
            t1_idx = len(tbl_rows)
            tbl_rows.append([
                "🎲 Teoria (1p)",
                f"~{ab_max*0.0787:.0f} (7.9%)",
                "—",
                "11.7/~60",
                "7.87%",
            ])

            sim_html = render_compact_html_table(
                headers=["Strategia", "Min.1p", "3+", "Śr/MAX", "/100p"],
                rows_data=tbl_rows,
                alignments=["left", "right", "right", "right", "right"],
                highlight_idx=best_idx,
                theory_indices=[t3_idx, t1_idx],
            )

            # Bilans PLN dla lidera 1p oraz lidera 3p
            pln_parts = []
            if best_1p is not None:
                c1p = best_1p[6] * 2
                w1p = best_1p[5] * 14
                pln_parts.append(f"Lider 1p ({best_1p[1]}): **{w1p - c1p:+d} zł** (zwrot {w1p/max(1,c1p)*100:.1f}%)")
            if best_3p is not None:
                c3p = best_3p[6] * 2
                w3p = best_3p[5] * 14
                c1t = ab_max * 2
                w1t = best_3p[7] * 4 + best_3p[3] * 18
                pln_parts.append(
                    f"Lider 3p ({best_3p[1]}): 3 pary = **{w3p - c3p:+d} zł** ({w3p/max(1,c3p)*100:.1f}%), "
                    f"kupon 3 licz. = **{w1t - c1t:+d} zł** ({w1t/max(1,c1t)*100:.1f}%)"
                )

            st.session_state["v405_sim_html"] = sim_html
            st.session_state["v405_sim_pln"] = f"💶 Symulacja PLN ({ab_max}g): " + " | ".join(pln_parts)
            st.session_state["v405_sim_msg"] = (
                f"⚡ **Lider ({ab_max}g bez nocy):** **{best_all[1]}** — "
                f"`Min.1p`: **{best_all[2]['hits']}x ({best_all[2]['hits']/max(1, ab_max)*100:.1f}%)**, "
                f"`Śr/MAX`: **{best_all[2]['avg_gap']:.1f}/{best_all[2]['max_gap']}g**, "
                f"jakość: **{best_all[4]:.2f}%** (teoria `7.87%`)."
            )

        if "v405_sim_msg" in st.session_state:
            st.success(st.session_state["v405_sim_msg"])
        if "v405_sim_html" in st.session_state:
            st.markdown(st.session_state["v405_sim_html"], unsafe_allow_html=True)
        if "v405_sim_pln" in st.session_state:
            st.caption(st.session_state["v405_sim_pln"])

    # -----------------------------------------------------------------
    # 4. ZESTAWIENIE OKIEN + RANKING 20 + NAJCZĘSTSZE (WSZYSTKIE W JEDNOLITYM HTML!)
    # -----------------------------------------------------------------
    df_pred, latest_win_freq, latest_win_t1, _ = det_scorer_live(latest_idx, return_df=True)

    with st.expander(f"📊 Zestawienie Okien (Z25 + 5–15) + Ranking 20 ({active_name})", expanded=False):
        st.markdown("##### 📊 Okna (ost. 30 ciągłych gier)")
        ov_rows = [[
            "🎯 Z25" if is_z25 else "Z25",
            f"{z25_summary['b1']:02d},{z25_summary['b2']:02d},{z25_summary['b3']:02d}",
            f"{z25_summary['top3_2p_30']}/{z25_summary['n_r30']} ({z25_summary['top3_2p_30']/z25_summary['n_r30']*100:.0f}%)",
            f"{z25_summary['top3_3z3_30']}x",
            f"{z25_summary['top3_max_30']}/{z25_summary['top3_curr_30']}",
        ]]
        for w_val in ranked_all:
            wi = win_summary[w_val]
            ov_rows.append([
                f"🎯 O.{w_val}" if (not is_z25 and w_val == best_win) else f"O.{w_val}",
                f"{wi['b1']:02d},{wi['b2']:02d},{wi['b3']:02d}",
                f"{wi['top3_2p_30']}/{wi['n_r30']} ({wi['top3_2p_30']/wi['n_r30']*100:.0f}%)",
                f"{wi['top3_3z3_30']}x",
                f"{wi['top3_max_30']}/{wi['top3_curr_30']}",
            ])
        st.markdown(
            render_compact_html_table(
                headers=["Okno", "Trójka", "2+/3", "3/3", "MAX/Ter"],
                rows_data=ov_rows,
                alignments=["left", "center", "right", "right", "right"],
                highlight_idx=0 if is_z25 else (1 + ranked_all.index(best_win)),
            ),
            unsafe_allow_html=True,
        )

        st.markdown(f"##### 📋 Ranking 20 liczb ({active_name})")
        rank_rows = [
            [r["Rank"], r["Kula_lbl"], r["Poz."], f"{r['Score']:.1f}", r["Status"]]
            for _, r in df_pred.iterrows()
        ]
        st.markdown(
            render_compact_html_table(
                headers=["#", "Kula", "Poz.", "Pkt", "Status"],
                rows_data=rank_rows,
                alignments=["left", "left", "center", "right", "right"],
                highlight_idx=0,
                max_height=340,
                bold_last=False,
            ),
            unsafe_allow_html=True,
        )

        st.markdown(f"##### 🔥 Najczęstsze w {active_name}")
        curr_set_now = all_sets[latest_idx]
        hot_tmp = []
        for b_num in range(1, 71):
            fc = latest_win_freq[b_num]
            if fc == 0:
                continue
            in_l = (b_num in curr_set_now)
            pos_l = (all_lists[latest_idx].index(b_num) + 1) if in_l else None
            hot_tmp.append((
                latest_win_t1[b_num], fc, 1 if in_l else 0,
                [f"{b_num:02d}", f"{fc}x ({fc/best_win*100:.0f}%)", f"{latest_win_t1[b_num]}x", f"✅ P{pos_l:02d}" if in_l else "⏳"]
            ))
        hot_tmp.sort(key=lambda x: (-x[0], -x[1], -x[2]))
        st.markdown(
            render_compact_html_table(
                headers=["Kula", "W oknie", "T+1", "Gra?"],
                rows_data=[x[3] for x in hot_tmp[:20]],
                alignments=["left", "right", "right", "right"],
                max_height=320,
                bold_last=False,
            ),
            unsafe_allow_html=True,
        )

    # -----------------------------------------------------------------
    # 5. TABELA NA DOLE PIERWSZEJ STRONY (PRZEŁĄCZNIK ODSTĘPÓW: 2/2 LUB 2+/3!)
    # -----------------------------------------------------------------
    st.divider()
    st.markdown(f"##### 📋 Tabela ostatnich wyników na żywo ({active_name} — bez przerw nocnych)")
    detail_opts = [opt for opt in [20, 40, 100, 200, 300] if opt <= len(valid_indices_all)] or [len(valid_indices_all)]
    def_det_idx = detail_opts.index(40) if 40 in detail_opts else (len(detail_opts) - 1)
    detail_bt = st.radio(
        "Liczba ciągłych losowań:",
        options=detail_opts,
        index=def_det_idx,
        horizontal=True,
        key="v405_det_bt",
    )
    gap_mode_lbl = st.radio(
        "Tryb licznika odstępów i paska DNA:",
        options=["✅ 2+/3 (Trójka, próg >8)", "🔴 2/2 (Para #1+#2, próg >15)"],
        index=0,
        horizontal=True,
        key="v405_gap_mode",
    )
    is_trio_gap = gap_mode_lbl.startswith("✅")
    drought_thr = 8 if is_trio_gap else 15

    table_valid_chron = valid_indices_all[-detail_bt:]
    need_earliest = table_valid_chron[0]
    if is_z25:
        det_scorer_tbl = shared_z25
    elif need_earliest < live_earliest:
        det_scorer_tbl = build_v40_scorer(
            all_lists, all_sets, valid_trans, best_win, need_earliest,
            engine_mode=active_mode, pair_mode=active_pf
        )
    else:
        det_scorer_tbl = det_scorer_live

    chron_entries = []
    miss_2of2 = 0
    miss_2p3 = 0
    cnt_2p3 = cnt_3z3 = cnt_2z2 = cnt_1p2 = 0

    for t_s in table_valid_chron:
        cands_s, _, _, _, _ = det_scorer_tbl(t_s, return_df=False)
        nxt = all_sets[t_s + 1]
        balls5 = [int(cands_s[k]["Kula"]) for k in range(5)]
        hf5 = [b in nxt for b in balls5]
        h3 = sum(1 for x in hf5[:3] if x)
        h2 = (1 if hf5[0] else 0) + (1 if hf5[1] else 0)

        if h3 >= 2:
            cnt_2p3 += 1
            miss_2p3 = 0
        else:
            miss_2p3 += 1
        if h3 == 3:
            cnt_3z3 += 1
        if h2 == 2:
            cnt_2z2 += 1
            miss_2of2 = 0
        else:
            miss_2of2 += 1
        if h2 >= 1:
            cnt_1p2 += 1

        chron_entries.append({
            "t_s": t_s,
            "target_id": all_ids[t_s + 1],
            "target_time": all_times[t_s + 1],
            "balls5": balls5,
            "hf5": hf5,
            "h3": h3,
            "h2": h2,
            "miss_2of2": miss_2of2,
            "miss_2p3": miss_2p3,
        })

    n_tbl = max(1, len(chron_entries))
    g2_tbl = _analyze_gaps([e["h2"] == 2 for e in chron_entries])
    g3_tbl = _analyze_gaps([e["h3"] >= 2 for e in chron_entries])
    st.caption(
        f"Ost. **{n_tbl}** ciągłych gier ({active_name}): "
        f"**2+/3: {cnt_2p3}/{n_tbl} ({cnt_2p3/n_tbl*100:.1f}%)** [3/3: **{cnt_3z3}x**, odst. 2+/3: akt. **{g3_tbl['curr_gap']}g** / max **{g3_tbl['max_gap']}g**] | "
        f"Para `#1+#2`: **2/2: {cnt_2z2}x ({cnt_2z2/n_tbl*100:.1f}%)**, min.1/2: **{cnt_1p2}/{n_tbl}**, "
        f"odst. 2/2: akt. **{g2_tbl['curr_gap']}g** / max **{g2_tbl['max_gap']}g**."
    )

    dna_cells = []
    for e in chron_entries:
        act_miss = e["miss_2p3"] if is_trio_gap else e["miss_2of2"]
        if e["h3"] == 3:
            bg = "#ffd166"; ttl = f"#{e['target_id']} ({e['target_time']}) 🏆 3/3"
        elif e["h2"] == 2:
            bg = "#ff2e2e"; ttl = f"#{e['target_id']} ({e['target_time']}) 🔴 2/2 (Para)"
        elif e["h3"] == 2:
            bg = "#00e676"; ttl = f"#{e['target_id']} ({e['target_time']}) ✅ 2/3"
        elif act_miss > drought_thr:
            bg = "#f59e0b"; ttl = f"#{e['target_id']} ({e['target_time']}) ⚠️ Odstęp: {act_miss}"
        else:
            bg = "#273043"; ttl = f"#{e['target_id']} ({e['target_time']}) {e['h3']}/3"
        dna_cells.append(f"<span title='{ttl}' style='display:inline-block;width:6px;height:13px;background:{bg};margin:1px;border-radius:1px;'></span>")

    def pill(b, hit, main_pair=True):
        if hit:
            bg = "rgba(0,230,118,0.34)" if main_pair else "rgba(0,180,216,0.38)"
            brd = "#ffd166" if main_pair else "#00e676"
            return f"<span style='display:inline-block;min-width:23px;text-align:center;padding:1px 2px;border:1.5px solid {brd};border-radius:4px;background:{bg};color:#fff;font-weight:900;font-size:11px;'>{b:02d}</span>"
        return f"<span style='display:inline-block;min-width:23px;text-align:center;padding:1px 2px;border:1px solid #2b303c;border-radius:4px;background:#151821;color:#9da3af;font-size:11px;'>{b:02d}</span>"

    hist_rows = []
    rev_entries = list(reversed(chron_entries))
    for i_r, e in enumerate(rev_entries):
        h3, h2 = e["h3"], e["h2"]
        act_miss = e["miss_2p3"] if is_trio_gap else e["miss_2of2"]
        is_hit_mode = (h3 >= 2) if is_trio_gap else (h2 == 2)
        b5, hf5 = e["balls5"], e["hf5"]

        if h3 == 3:
            res_badge = "<span style='background:#ffd166;color:#000;font-weight:900;padding:1px 4px;border-radius:4px;font-size:10px;'>3/3</span>"
            row_bg = "background:rgba(255,209,102,0.16);border-left:3px solid #ffd166;"
        elif h2 == 2:
            res_badge = "<span style='background:#ff2e2e;color:#fff;font-weight:900;padding:1px 4px;border-radius:4px;font-size:10px;'>2/2</span>"
            row_bg = "background:rgba(255,46,46,0.20);border-left:3px solid #ff2e2e;"
        elif h3 == 2:
            res_badge = "<span style='background:rgba(0,230,118,0.28);color:#00e676;border:1px solid #00e676;font-weight:900;padding:1px 4px;border-radius:4px;font-size:10px;'>2/3</span>"
            row_bg = "background:rgba(0,230,118,0.09);border-left:3px solid #00e676;"
        elif act_miss > drought_thr:
            res_badge = f"<span style='color:#fcd34d;font-size:10px;'>{h3}/3</span>"
            row_bg = "background:rgba(245,158,11,0.12);border-left:3px solid #f59e0b;"
        else:
            res_badge = f"<span style='color:#8a94a6;font-size:10px;'>{h3}/3</span>"
            row_bg = "border-left:3px solid transparent;"

        if is_hit_mode:
            gap_td = "<span style='color:#00e676;font-weight:900;font-size:10px;'>TRAF</span>" if is_trio_gap else "<span style='color:#ff9999;font-weight:900;font-size:10px;'>TRAF</span>"
        elif act_miss > drought_thr:
            gap_td = f"<span style='color:#fbbf24;font-weight:900;font-size:10.5px;'>⚠️{act_miss}</span>"
        else:
            gap_td = f"<span style='color:#6c7385;font-size:10.5px;'>{act_miss}</span>"

        c4 = f"<span style='color:#00e676;font-weight:900;'>{b5[3]:02d}</span>" if hf5[3] else f"{b5[3]:02d}"
        c5 = f"<span style='color:#00e676;font-weight:900;'>{b5[4]:02d}</span>" if hf5[4] else f"{b5[4]:02d}"

        hist_rows.append(
            f"<tr style='border-bottom:1px solid #262a34;{row_bg}'>"
            f"<td style='padding:4px 4px;color:#fff;font-weight:700;font-size:10.5px;line-height:1.15;white-space:nowrap;'>"
            f"{e['target_id']}<br><span style='color:#8a94a6;font-weight:normal;font-size:9.5px;'>{e['target_time']}</span></td>"
            f"<td style='padding:4px 2px;text-align:center;white-space:nowrap;'>{pill(b5[0], hf5[0], True)} {pill(b5[1], hf5[1], True)} {pill(b5[2], hf5[2], False)}</td>"
            f"<td style='padding:4px 3px;text-align:center;white-space:nowrap;'>{res_badge}</td>"
            f"<td style='padding:4px 4px;text-align:right;white-space:nowrap;'>{gap_td}</td>"
            f"<td style='padding:4px 4px;text-align:center;color:#8a94a6;font-size:10px;white-space:nowrap;'>{c4}|{c5}</td>"
            f"</tr>"
        )

        if i_r + 1 < len(rev_entries):
            prev_t_s = rev_entries[i_r + 1]["t_s"]
            if (e["t_s"] - prev_t_s) > 1:
                hist_rows.append(
                    "<tr><td colspan='5' style='padding:4px 6px;background:#1a1e2e;color:#93c5fd;font-size:10px;text-align:center;border-bottom:1px solid #334155;'>"
                    "🌙 Przerwa nocna (23:54 ➔ 06:34) — pominięta"
                    "</td></tr>"
                )

    gap_hdr_lbl = "Odst.3" if is_trio_gap else "Odst.2"
    dna_warn_lbl = f"Odst. 2+/3 &gt;{drought_thr}" if is_trio_gap else f"Odst. 2/2 &gt;{drought_thr}"
    hist_html = (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
        f"body {{ margin:0; padding:0; background:#0e1117; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; }}"
        f".dna {{ background:#131722; border:1px solid #2d3342; border-radius:8px; padding:7px 8px; margin-bottom:7px; }}"
        f".leg {{ display:flex; flex-wrap:wrap; gap:8px; font-size:10px; color:#cbd5e1; margin-bottom:5px; }}"
        f".dot {{ display:inline-block; width:8px; height:8px; border-radius:2px; margin-right:3px; vertical-align:middle; }}"
        f".tc {{ max-height:460px; overflow-y:auto; overflow-x:auto; border:1.5px solid #333945; border-radius:9px; }}"
        f"table {{ width:100%; border-collapse:collapse; }}"
        f"thead {{ position:sticky; top:0; background:#161922; z-index:20; border-bottom:2px solid #333945; }}"
        f"th {{ padding:6px 3px; text-align:center; color:#ffd166; font-size:10.5px; white-space:nowrap; }}"
        f"</style></head><body>"
        f"<div class='dna'>"
        f"<div class='leg'>"
        f"<span><i class='dot' style='background:#ffd166;'></i>3/3</span>"
        f"<span><i class='dot' style='background:#ff2e2e;'></i>2/2 (Para)</span>"
        f"<span><i class='dot' style='background:#00e676;'></i>2/3</span>"
        f"<span><i class='dot' style='background:#f59e0b;'></i>{dna_warn_lbl}</span>"
        f"</div><div style='line-height:9px;word-break:break-all;'>{''.join(dna_cells)}</div></div>"
        f"<div class='tc'><table><thead><tr>"
        f"<th style='text-align:left;padding-left:5px;'>Los.</th><th>Trójka</th><th>Wyn.</th>"
        f"<th style='text-align:right;'>{gap_hdr_lbl}</th><th style='color:#9da3af;'>#4|5</th>"
        f"</tr></thead><tbody>{''.join(hist_rows)}</tbody></table></div></body></html>"
    )
    components.html(hist_html, height=535, scrolling=False)


# =====================================================================
# ZAKŁADKA 2: ARENA 6 STRATEGII (Z BAYESOWSKIM LIFT DLA MARKOWA I PARY!)
# =====================================================================
def render_strategy_arena(df_full, valid_trans, shared_o7_live, shared_z25, shared_warmup):
    n_draws = len(df_full)
    all_lists = df_full["numbers_list"].tolist()
    all_sets = df_full["numbers_set"].tolist()
    all_ids = df_full["draw_id"].tolist()
    all_times = df_full["draw_time"].tolist()
    latest_idx = n_draws - 1

    last_draw_id = int(all_ids[latest_idx])
    target_draw_id = last_draw_id + 1
    last_time_str = str(all_times[latest_idx]).strip()
    target_time_str, _, _, _, _ = _check_draw_freshness(last_time_str)

    st.caption(
        "6 strategii dla **3 liczb** bez podglądania przyszłości i bez przerw nocnych `23:54→06:34`. "
        "`Markow` i `Towarzysze` używają wskaźnika **Lift (Bayes)**, dzięki czemu szukają realnych powiązań, "
        "a nie tylko najczęstszych kul."
    )

    strat_meta = [
        ("z25", "🎯 Z25 Top-K (v4)", "🎯 Z25 Top-K", "#00b4d8"),
        ("v40", "🔁 Powtórki V40 (O.7)", "🔁 V40 (O.7)", "#ffd166"),
        ("sleep", "😴 Najdłużej Śpiące", "😴 Śpiące", "#4cc9f0"),
        ("markov", "🔗 Markow (Lift Bayes)", "🔗 Markow", "#c77dff"),
        ("cooc", "🤝 Towarzysze (Lift)", "🤝 Towarz.", "#00e676"),
        ("mix21", "⚡ Miks 2+1 (V40+Śp.)", "⚡ Miks 2+1", "#ff9f1c"),
    ]

    nums_mat = np.array(all_lists, dtype=np.int32) - 1  # indeksy 0..69 dla szybkiego NumPy

    def run_6_strategies(eval_start_idx, reuse_v40=None):
        v40_sc = reuse_v40 if reuse_v40 is not None else build_v40_scorer(
            all_lists, all_sets, valid_trans, w_size=7, earliest_eval_idx=eval_start_idx,
            engine_mode="hybrid", pair_mode="mixed_div"
        )

        last_seen = np.full(70, -1, dtype=np.int32)
        ball_cnt = np.zeros(70, dtype=np.float64)
        out_cnt = np.zeros(70, dtype=np.float64)
        cooc = np.zeros((70, 70), dtype=np.float64)
        trans = np.zeros((70, 70), dtype=np.float64)
        prior_w = 15.0  # siła wygładzania Bayesa dla Lift
        balls_arr = np.arange(70)

        def step_state(t_i):
            curr_idx = nums_mat[t_i]
            last_seen[curr_idx] = t_i
            ball_cnt[curr_idx] += 1.0
            cooc[np.ix_(curr_idx, curr_idx)] += 1.0
            if t_i >= 1 and valid_trans[t_i - 1]:
                prev_idx = nums_mat[t_i - 1]
                out_cnt[prev_idx] += 1.0
                trans[np.ix_(prev_idx, curr_idx)] += 1.0

        for t_i in range(eval_start_idx):
            step_state(t_i)

        picks_by_strat = {k: [] for k, _, _, _ in strat_meta}
        live_picks = {}
        live_notes = {}

        for t_c in range(eval_start_idx, n_draws):
            step_state(t_c)
            if t_c < latest_idx and not valid_trans[t_c]:
                continue

            curr_idx = nums_mat[t_c]
            tot_d = float(t_c + 1)

            # Bazowa, wygładzona częstość każdej kuli 1..70 (do neutralizacji efektu "najczęstszych kul")
            p_base = (ball_cnt + prior_w * THEO_SINGLE) / (tot_d + prior_w)

            cands_z25, _, _, _, _ = shared_z25(t_c, return_df=False)
            p_z25 = [int(cands_z25[0]["Kula"]), int(cands_z25[1]["Kula"]), int(cands_z25[2]["Kula"])]

            cands_v40, _, _, _, _ = v40_sc(t_c, return_df=False)
            p_v40 = [int(cands_v40[0]["Kula"]), int(cands_v40[1]["Kula"]), int(cands_v40[2]["Kula"])]

            # Najdłużej Śpiące
            gaps_arr = np.where(last_seen >= 0, t_c - last_seen, t_c + 1)
            sleep_order = np.lexsort((balls_arr, ball_cnt, -gaps_arr))
            p_sleep = [int(sleep_order[0] + 1), int(sleep_order[1] + 1), int(sleep_order[2] + 1)]

            # Następniki Markowa — wskaźnik Lift: P_bayes(y | x) / P_base(y) uśredniony po x z losowania T
            sub_trans = trans[curr_idx]                           # (20, 70)
            sub_out = out_cnt[curr_idx][:, None]                  # (20, 1)
            p_cond_m = (sub_trans + prior_w * p_base[None, :]) / (sub_out + prior_w)
            lift_m = (p_cond_m / p_base[None, :]).mean(axis=0)    # (70,)
            markov_order = np.lexsort((balls_arr, -lift_m))
            p_markov = [int(markov_order[0] + 1), int(markov_order[1] + 1), int(markov_order[2] + 1)]

            # Towarzysze (Pary) — wskaźnik Lift współwystępowania z kotwicą V40 (#1)
            anchor = p_v40[0]
            a_idx = anchor - 1
            exp_given_a = (19.0 / 69.0) * (p_base / THEO_SINGLE)
            p_cond_c = (cooc[a_idx] + prior_w * exp_given_a) / (ball_cnt[a_idx] + prior_w)
            lift_c = p_cond_c / np.maximum(1e-9, exp_given_a)
            lift_c[a_idx] = -1e9
            cooc_order = np.lexsort((balls_arr, -lift_c))
            p_cooc = [anchor, int(cooc_order[0] + 1), int(cooc_order[1] + 1)]

            p_mix = [p_v40[0], p_v40[1], p_sleep[0]]

            bundle = {
                "z25": p_z25, "v40": p_v40, "sleep": p_sleep,
                "markov": p_markov, "cooc": p_cooc, "mix21": p_mix,
            }

            if t_c < latest_idx:
                for sk, blist in bundle.items():
                    picks_by_strat[sk].append((t_c, blist))
            else:
                live_picks = bundle
                g_sl = [int(gaps_arr[b - 1]) for b in p_sleep]
                lm_top = [float(lift_m[b - 1]) for b in p_markov]
                lc_1, lc_2 = float(lift_c[p_cooc[1] - 1]), float(lift_c[p_cooc[2] - 1])
                live_notes = {
                    "z25": f"P{cands_z25[0]['pos_nr']:02d} · P{cands_z25[1]['pos_nr']:02d} · P{cands_z25[2]['pos_nr']:02d}",
                    "v40": "Okno 7 (spójne z Kartą)",
                    "sleep": f"przerwy: {g_sl[0]}g · {g_sl[1]}g · {g_sl[2]}g",
                    "markov": f"Lift: {lm_top[0]:.2f}x · {lm_top[1]:.2f}x · {lm_top[2]:.2f}x",
                    "cooc": f"baza {anchor:02d} | Lift: {lc_1:.2f}x, {lc_2:.2f}x",
                    "mix21": f"V40 ({p_v40[0]:02d},{p_v40[1]:02d}) + śpiąca {p_sleep[0]:02d} ({g_sl[0]}g)",
                }

        # Radar Śpiących (Top 10)
        gaps_now = np.where(last_seen >= 0, latest_idx - last_seen, n_draws)
        top10_idx = np.lexsort((balls_arr, ball_cnt, -gaps_now))[:10]
        sleep_radar_rows = []
        for bi in top10_idx:
            bi = int(bi)
            g_n = int(gaps_now[bi])
            bc = int(ball_cnt[bi])
            avg_g = (n_draws - bc) / max(1, bc)
            last_str = f"#{all_ids[int(last_seen[bi])]}" if last_seen[bi] >= 0 else "brak"
            sleep_radar_rows.append([f"{bi + 1:02d}", f"{g_n}g", f"{avg_g:.1f}g", last_str])

        return picks_by_strat, live_picks, live_notes, sleep_radar_rows

    valid_all_arena = [t for t in range(35, latest_idx) if valid_trans[t]]
    recent_start = valid_all_arena[-30] if len(valid_all_arena) >= 30 else max(35, latest_idx - 35)
    can_reuse = (recent_start >= max(35, latest_idx - 45))
    rec_picks, live_picks, live_notes, sleep_radar_rows = run_6_strategies(
        recent_start, reuse_v40=(shared_o7_live if can_reuse else None)
    )

    cards_html_parts = []
    for sk, s_name, _, s_col in strat_meta:
        hist_30 = rec_picks[sk][-30:]
        n30 = max(1, len(hist_30))
        h2_30 = h3_30 = 0
        for t_c, blist in hist_30:
            nxt = all_sets[t_c + 1]
            hc = sum(1 for b in blist if b in nxt)
            if hc >= 2:
                h2_30 += 1
            if hc == 3:
                h3_30 += 1

        pills = " ".join(
            f"<span style='display:inline-block; min-width:36px; text-align:center; background:#e63946; color:#fff; "
            f"font-weight:900; font-size:17px; padding:3px 7px; border-radius:8px; border:2px solid {s_col};'>{b:02d}</span>"
            for b in live_picks[sk]
        )
        cards_html_parts.append(
            f"<div style='background:#131722; border-left:4px solid {s_col}; border-top:1px solid #2a3040; "
            f"border-right:1px solid #2a3040; border-bottom:1px solid #2a3040; border-radius:10px; padding:8px 10px; margin-bottom:8px;'>"
            f"<div style='display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:6px;'>"
            f"<span style='font-size:12.5px; font-weight:900; color:{s_col};'>{s_name}</span>"
            f"<span style='font-size:10.5px; color:#d0d7de; background:#1e2536; padding:2px 6px; border-radius:6px; white-space:nowrap;'>"
            f"{n30}g: <b>{h2_30}/{n30}</b> ({h2_30/n30*100:.0f}%) | 3/3: <b>{h3_30}x</b></span>"
            f"</div>"
            f"<div style='display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px;'>"
            f"<div style='display:flex; gap:6px;'>{pills}</div>"
            f"<div style='font-size:10.5px; color:#9da3af;'>{live_notes[sk]}</div>"
            f"</div></div>"
        )

    st.markdown(f"##### 📱 Typy 6 Strategii na #{target_draw_id} ({target_time_str})")
    st.markdown("".join(cards_html_parts), unsafe_allow_html=True)

    arena_n = sum(1 for t in range(shared_warmup, latest_idx) if valid_trans[t])
    if st.button(
        f"🏟️ Porównaj 6 strategii na całej bazie ({arena_n} ciągłych gier)",
        type="primary", use_container_width=True, key="v405_arena_run_btn"
    ):
        with st.spinner(f"Liczę krocząco 6 strategii na {arena_n} ciągłych losowaniach..."):
            full_picks, _, _, _ = run_6_strategies(shared_warmup, reuse_v40=None)
            tbl_arena = []
            raw_effs = []
            best_info = None
            for sk, s_name, s_short, _ in strat_meta:
                plist = full_picks[sk]
                n_pl = max(1, len(plist))
                flags_2p = []
                cnt_3z3 = cnt_2z3 = pair_wins = 0
                pair_tot = n_pl * 3

                for t_c, blist in plist:
                    nxt = all_sets[t_c + 1]
                    hc = sum(1 for b in blist if b in nxt)
                    flags_2p.append(hc >= 2)
                    if hc == 3:
                        cnt_3z3 += 1
                        pair_wins += 3
                    elif hc == 2:
                        cnt_2z3 += 1
                        pair_wins += 1

                g = _analyze_gaps(flags_2p)
                eff_100 = (pair_wins / max(1, pair_tot)) * 100.0
                raw_effs.append(eff_100)
                if best_info is None or eff_100 > best_info["eff"]:
                    best_info = {
                        "name": s_name, "g": g, "n_pl": n_pl, "c3": cnt_3z3, "c2": cnt_2z3,
                        "eff": eff_100, "pw": pair_wins, "pt": pair_tot,
                    }
                tbl_arena.append([
                    s_short,
                    f"{g['hits']} ({g['hits']/n_pl*100:.1f}%)",
                    f"{cnt_3z3}x",
                    f"{g['avg_gap']:.1f}/{g['max_gap']}",
                    f"{eff_100:.2f}%",
                ])

            best_idx = int(np.argmax(raw_effs))
            t_idx = len(tbl_arena)
            tbl_arena.append([
                "🎲 Teoria",
                f"~{arena_n*0.1944:.0f} (19.4%)",
                f"~{arena_n*0.0208:.0f}x",
                "4.1/~23",
                "7.87%",
            ])

            arena_html = render_compact_html_table(
                headers=["Strategia", "2+/3", "3/3", "Śr/MAX", "/100p"],
                rows_data=tbl_arena,
                alignments=["left", "right", "right", "right", "right"],
                highlight_idx=best_idx,
                theory_indices=[t_idx],
            )

            cost_3p = best_info["pt"] * 2
            win_3p = best_info["pw"] * 14
            cost_1t = best_info["n_pl"] * 2
            win_1t = best_info["c2"] * 4 + best_info["c3"] * 18

            st.session_state["v405_arena_html"] = arena_html
            st.session_state["v405_arena_pln"] = (
                f"💶 Symulacja PLN ({best_info['name']}, {best_info['n_pl']}g): "
                f"3 pary (6 zł/los) = **{win_3p - cost_3p:+d} zł** (zwrot {win_3p/max(1,cost_3p)*100:.1f}%) | "
                f"1 kupon 3 licz. (2 zł/los) = **{win_1t - cost_1t:+d} zł** (zwrot {win_1t/max(1,cost_1t)*100:.1f}%)."
            )
            st.session_state["v405_arena_msg"] = (
                f"🏆 **Arena ({arena_n}g bez nocy):** Lider: **{best_info['name']}** — "
                f"`2+/3`: **{best_info['g']['hits']}x ({best_info['g']['hits']/best_info['n_pl']*100:.1f}%)**, "
                f"`3/3`: **{best_info['c3']}x**, przerwa: **{best_info['g']['avg_gap']:.1f}/{best_info['g']['max_gap']}g**, "
                f"jakość: **{best_info['eff']:.2f}%** (teoria `7.87%`)."
            )

    if "v405_arena_msg" in st.session_state:
        st.success(st.session_state["v405_arena_msg"])
    if "v405_arena_html" in st.session_state:
        st.markdown(st.session_state["v405_arena_html"], unsafe_allow_html=True)
    if "v405_arena_pln" in st.session_state:
        st.caption(st.session_state["v405_arena_pln"])

    with st.expander("😴 Radar Śpiących (Top 10 z 70) + Ostatnie 20 gier", expanded=False):
        st.markdown("##### 😴 10 kul z najdłuższą przerwą")
        st.markdown(
            render_compact_html_table(
                headers=["Kula", "Nie była", "Śr.", "Ostatnio"],
                rows_data=sleep_radar_rows,
                alignments=["left", "right", "right", "right"],
                highlight_idx=0,
                bold_last=False,
            ),
            unsafe_allow_html=True,
        )

        st.markdown("##### 📋 Ostatnie 20 ciągłych losowań — wybierz strategię")
        s_labels = {s_short: sk for sk, _, s_short, _ in strat_meta}
        sel_s_lbl = st.radio(
            "Strategia:", options=list(s_labels.keys()), index=0,
            horizontal=True, key="v405_arena_hist_pick", label_visibility="collapsed"
        )
        sel_sk = s_labels[sel_s_lbl]
        h_rows = []
        for t_c, blist in rec_picks[sel_sk][-20:][::-1]:
            nxt = all_sets[t_c + 1]
            hc = sum(1 for b in blist if b in nxt)
            b_str = " · ".join(
                f"<span style='color:#00e676;font-weight:900;'>{b:02d}</span>" if b in nxt else f"{b:02d}"
                for b in blist
            )
            res_str = "🏆 3/3" if hc == 3 else ("✅ 2/3" if hc == 2 else f"{hc}/3")
            h_rows.append([f"#{all_ids[t_c + 1]} ({all_times[t_c + 1]})", b_str, res_str])
        st.markdown(
            render_compact_html_table(
                headers=["Losowanie", "Trójka", "Wynik"],
                rows_data=h_rows,
                alignments=["left", "center", "right"],
                max_height=340,
            ),
            unsafe_allow_html=True,
        )


# =====================================================================
# ZAKŁADKA 3: AUDYT LOSOWOŚCI (BEZ PRZERW NOCNYCH + JEDNOLITY HTML)
# =====================================================================
def render_randomness_audit(df_full, valid_trans):
    n_draws = len(df_full)
    n_valid_t1 = sum(1 for v in valid_trans if v)
    n_excluded = len(valid_trans) - n_valid_t1

    if n_draws < 50 or n_valid_t1 < 30:
        st.warning(f"Za mało danych do audytu ({n_draws} losowań; wymagane min. 50).")
        return

    st.caption(
        f"Weryfikacja losowości na **{n_draws}** losowaniach (**{n_valid_t1}** ciągłych przejść; "
        f"wykluczono **{n_excluded}** przerw nocnych / luk). **p ≥ 0.05** = zgodne z losowością."
    )

    if not st.button(f"🧪 Uruchom Audyt Losowości ({n_draws} gier)", type="primary", use_container_width=True, key="v405_audit_run_btn"):
        if "v405_audit_res" not in st.session_state:
            return
    else:
        def norm_p_two_sided(z_val):
            return math.erfc(abs(z_val) / math.sqrt(2.0))

        def chi2_p_right(x_val, df_val):
            if x_val <= 0:
                return 1.0
            try:
                from scipy.stats import chi2
                return float(chi2.sf(x_val, df_val))
            except Exception:
                a = 2.0 / (9.0 * df_val)
                z = ((x_val / df_val) ** (1.0 / 3.0) - (1.0 - a)) / math.sqrt(a)
                return 0.5 * math.erfc(z / math.sqrt(2.0))

        all_lists = df_full["numbers_list"].tolist()
        all_sets = df_full["numbers_set"].tolist()
        p_base = 20.0 / 70.0
        q_base = 50.0 / 70.0

        counts = [0] * 71
        for d_set in all_sets:
            for b in d_set:
                counts[b] += 1

        exp_ball = n_draws * p_base
        se_ball = math.sqrt(n_draws * p_base * q_base)
        chi2_naive = sum(((counts[b] - exp_ball) ** 2) / exp_ball for b in range(1, 71))
        chi2_stat = chi2_naive * (69.0 / 50.0)
        p_chi2 = chi2_p_right(chi2_stat, 69)

        ball_rows = []
        for b in range(1, 71):
            z_b = (counts[b] - exp_ball) / se_ball
            ball_rows.append((b, counts[b], f"{counts[b]} ({counts[b] / n_draws * 100:.1f}%)", f"{z_b:+.2f}", f"{norm_p_two_sided(z_b):.3f}", abs(z_b) >= 1.96))
        ball_rows.sort(key=lambda x: -x[1])
        n_balls_sig = sum(1 for r in ball_rows if r[5])

        mu_rep = (20.0 * 20.0) / 70.0
        var_rep = 10000.0 / 3381.0

        reps_t1 = [len(all_sets[i].intersection(all_sets[i + 1])) for i in range(n_draws - 1) if valid_trans[i]]
        n_t1 = max(1, len(reps_t1))
        avg_r1 = sum(reps_t1) / n_t1
        z_r1 = (avg_r1 - mu_rep) / math.sqrt(var_rep / n_t1)
        p_r1 = norm_p_two_sided(z_r1)

        reps_t2 = [
            len(all_sets[i].intersection(all_sets[i + 2]))
            for i in range(n_draws - 2)
            if valid_trans[i] and valid_trans[i + 1]
        ]
        n_t2 = max(1, len(reps_t2))
        avg_r2 = sum(reps_t2) / n_t2
        z_r2 = (avg_r2 - mu_rep) / math.sqrt(var_rep / n_t2)
        p_r2 = norm_p_two_sided(z_r2)

        hit_after_in = sum(reps_t1)
        prob_after_in = hit_after_in / (n_t1 * 20)
        prob_after_out = (n_t1 * 20 - hit_after_in) / (n_t1 * 50)

        win_len = 7
        bucket_tot = {k: 0 for k in range(5)}
        bucket_hit = {k: 0 for k in range(5)}
        freq_win = [0] * 71
        for i in range(win_len):
            for b in all_sets[i]:
                freq_win[b] += 1

        for t_i in range(win_len - 1, n_draws - 1):
            nxt_set = all_sets[t_i + 1]
            if valid_trans[t_i]:
                for b in range(1, 71):
                    bk = freq_win[b] if freq_win[b] < 4 else 4
                    bucket_tot[bk] += 1
                    if b in nxt_set:
                        bucket_hit[bk] += 1
            for b in all_sets[t_i - win_len + 1]:
                freq_win[b] -= 1
            for b in nxt_set:
                freq_win[b] += 1

        bucket_labels = {0: "0x (zimna)", 1: "1x", 2: "2x (norma)", 3: "3x", 4: "4x+ (gorąca)"}
        hot_rows = []
        for bk in range(5):
            tot_b = bucket_tot[bk]
            if tot_b == 0:
                continue
            rate_b = bucket_hit[bk] / tot_b
            z_bk = (rate_b - p_base) / math.sqrt(p_base * q_base / tot_b)
            hot_rows.append([bucket_labels[bk], f"{rate_b * 100:.2f}%", f"{(rate_b - p_base) * 100:+.2f}", f"{norm_p_two_sided(z_bk):.3f}"])

        pos_hits = [0] * 20
        for i in range(n_draws - 1):
            if not valid_trans[i]:
                continue
            curr_l = all_lists[i]
            nxt_s = all_sets[i + 1]
            for p_idx in range(20):
                if curr_l[p_idx] in nxt_s:
                    pos_hits[p_idx] += 1

        pos_rows = []
        se_pos = math.sqrt(p_base * q_base / n_t1)
        for p_idx in range(20):
            rate_p = pos_hits[p_idx] / n_t1
            z_p = (rate_p - p_base) / se_pos
            pos_rows.append((z_p, [f"P{p_idx + 1:02d}", f"{pos_hits[p_idx]}", f"{rate_p * 100:.1f}%", f"{z_p:+.2f}", f"{norm_p_two_sided(z_p):.3f}"]))
        pos_rows.sort(key=lambda x: -x[0])
        n_pos_sig = sum(1 for z_p, _ in pos_rows if abs(z_p) >= 1.96)

        st.session_state["v405_audit_res"] = {
            "chi2_stat": chi2_stat, "p_chi2": p_chi2, "n_balls_sig": n_balls_sig,
            "avg_r1": avg_r1, "p_r1": p_r1, "avg_r2": avg_r2, "p_r2": p_r2,
            "prob_after_in": prob_after_in, "prob_after_out": prob_after_out,
            "top_balls": [[f"{r[0]:02d}", r[2], r[3], r[4]] for r in ball_rows[:5]],
            "bot_balls": [[f"{r[0]:02d}", r[2], r[3], r[4]] for r in ball_rows[-5:]],
            "hot_rows": hot_rows,
            "pos_rows": [r[1] for r in pos_rows],
            "n_pos_sig": n_pos_sig,
        }

    res = st.session_state["v405_audit_res"]

    def verdict(p_val):
        return "✅ Losowe" if p_val >= 0.05 else "⚠️ p<0.05"

    st.markdown("##### 📋 Główne testy losowości (bez przerw nocnych)")
    st.markdown(
        render_compact_html_table(
            headers=["Test", "Wynik", "p-val", "Ocena"],
            rows_data=[
                ["1. Równom. 1–70", f"χ²={res['chi2_stat']:.1f} (~69)", f"{res['p_chi2']:.3f}", verdict(res["p_chi2"])],
                ["2a. Powt. T➔T+1", f"{res['avg_r1']:.2f} (5.71)", f"{res['p_r1']:.3f}", verdict(res["p_r1"])],
                ["2b. Echo T➔T+2", f"{res['avg_r2']:.2f} (5.71)", f"{res['p_r2']:.3f}", verdict(res["p_r2"])],
                ["2c. Autokor. 1", f"{res['prob_after_in']*100:.1f}% vs {res['prob_after_out']*100:.1f}%", f"{res['p_r1']:.3f}", verdict(res["p_r1"])],
            ],
            alignments=["left", "right", "right", "right"],
        ),
        unsafe_allow_html=True,
    )

    st.markdown("##### 🔥 Test 3: Gorące vs zimne kule (okno 7g)")
    st.markdown(
        render_compact_html_table(
            headers=["Stan (7g)", "Traf.", "vs 28.6%", "p-val"],
            rows_data=res["hot_rows"],
            alignments=["left", "right", "right", "right"],
        ),
        unsafe_allow_html=True,
    )

    st.markdown(f"##### 🎯 Test 4: Pozycje 1–20 (istotnych: {res['n_pos_sig']}/20, losowo ~1)")
    st.markdown(
        render_compact_html_table(
            headers=["Poz.", "Powt.", "Traf.%", "Z", "p-val"],
            rows_data=res["pos_rows"],
            alignments=["left", "right", "right", "right", "right"],
            max_height=340,
        ),
        unsafe_allow_html=True,
    )

    st.markdown(f"##### 🎱 Skrajne kule 1–70 (poza ±1.96σ: {res['n_balls_sig']}/70, losowo ~3.5)")
    st.caption("5 najczęstszych:")
    st.markdown(
        render_compact_html_table(["Kula", "Traf. (%)", "Z", "p-val"], res["top_balls"], ["left", "right", "right", "right"]),
        unsafe_allow_html=True,
    )
    st.caption("5 najrzadszych:")
    st.markdown(
        render_compact_html_table(["Kula", "Traf. (%)", "Z", "p-val"], res["bot_balls"], ["left", "right", "right", "right"]),
        unsafe_allow_html=True,
    )


# =====================================================================
# OPCJONALNE AUTO-ODŚWIEŻANIE (NATYWNY st.fragment — ZERO ZEWNĘTRZNYCH BIBLIOTEK)
# =====================================================================
def _mount_auto_refresh(interval_sec):
    if interval_sec <= 0 or not hasattr(st, "fragment"):
        return

    @st.fragment(run_every=interval_sec)
    def _auto_tick():
        now_ts = datetime.now().timestamp()
        last_ts = st.session_state.get("v405_last_auto_ts")
        if last_ts is None:
            st.session_state["v405_last_auto_ts"] = now_ts
            return
        if (now_ts - last_ts) >= (interval_sec - 1.5):
            st.session_state["v405_last_auto_ts"] = now_ts
            try:
                st.cache_data.clear()
            except Exception:
                pass
            st.rerun()

    _auto_tick()


# =====================================================================
# GŁÓWNY PANEL V40.5 MOBILE
# =====================================================================
def render_v405_mobile_panel():
    # Kompaktowy nagłówek + odświeżanie + auto-odświeżanie
    st.markdown("### 🎯 Panel Keno V40.5 Mobile")

    if st.button("🔄 Odśwież wyniki teraz", type="primary", use_container_width=True, key="v405_refresh_now_btn"):
        try:
            st.cache_data.clear()
        except Exception:
            pass
        st.session_state["v405_last_auto_ts"] = datetime.now().timestamp()
        for k_clr in [
            "v405_sim_html", "v405_sim_msg", "v405_sim_pln",
            "v405_arena_html", "v405_arena_msg", "v405_arena_pln",
            "v405_audit_res",
        ]:
            st.session_state.pop(k_clr, None)
        st.rerun()

    auto_map = {"Wył.": 0, "Co 30s": 30, "Co 60s": 60}
    c_top1, c_top2 = st.columns([1.15, 1.0])
    with c_top1:
        hist_opt = st.radio(
            "Historia:",
            options=[1500, 300, 150],
            index=0,
            horizontal=True,
            key="v405_hist_opt",
        )
    with c_top2:
        auto_lbl = st.radio(
            "Auto-odśwież.:",
            options=list(auto_map.keys()),
            index=0,
            horizontal=True,
            key="v405_auto_ref",
        )

    _mount_auto_refresh(auto_map[auto_lbl])

    df_raw, status_msg = fetch_keno_history(target_draws=1850)
    if df_raw.empty or len(df_raw) < 110:
        st.error(status_msg if df_raw.empty else f"Za mało danych ({len(df_raw)}; wymagane min. 110).")
        return

    if st.session_state.get("v405_active_hist") != hist_opt:
        for k_clr in [
            "v405_sim_html", "v405_sim_msg", "v405_sim_pln",
            "v405_arena_html", "v405_arena_msg", "v405_arena_pln",
            "v405_audit_res",
        ]:
            st.session_state.pop(k_clr, None)
        st.session_state["v405_active_hist"] = hist_opt

    keep_rows = min(len(df_raw), hist_opt + 100)
    df_full = df_raw.tail(keep_rows).reset_index(drop=True)
    valid_trans = compute_valid_transitions(df_full)
    excluded_night = sum(1 for v in valid_trans if not v)

    all_lists = df_full["numbers_list"].tolist()
    all_sets = df_full["numbers_set"].tolist()
    all_ids = df_full["draw_id"].tolist()
    all_times = df_full["draw_time"].tolist()
    n_draws = len(df_full)
    latest_idx = n_draws - 1

    last_draw_id = int(all_ids[latest_idx])
    target_draw_id = last_draw_id + 1
    last_time_str = str(all_times[latest_idx]).strip()
    target_time_str, delay_min, now_str, is_night_break, cd_txt = _check_draw_freshness(last_time_str)

    if is_night_break:
        st.warning(
            f"🌙 **Przerwa nocna (23:54–06:34 | {now_str}):** ostatnie **#{last_draw_id} ({last_time_str})** "
            f"➔ kolejne o **{target_time_str}** ({cd_txt}). Przejścia nocne pominięte."
        )
    elif delay_min is not None and delay_min >= 0.5:
        st.warning(
            f"⏰ **Nieaktualne ({now_str}):** losowanie **#{target_draw_id} ({target_time_str})** już się zamknęło ({cd_txt} temu; "
            f"pobrane: #{last_draw_id} z {last_time_str}). Kliknij **Odśwież**."
        )
    else:
        st.success(
            f"🟢 **Aktualne ({now_str}):** ost. **#{last_draw_id} ({last_time_str})** "
            f"➔ **#{target_draw_id} ({target_time_str}, {cd_txt})** | baza: {n_draws} (-{excluded_night} nocy)"
        )

    shared_warmup = max(70, min(100, n_draws // 4))
    live_earliest = max(35, latest_idx - 45)
    shared_o7_live = build_v40_scorer(
        all_lists, all_sets, valid_trans, w_size=7, earliest_eval_idx=live_earliest,
        engine_mode="hybrid", pair_mode="mixed_div"
    )
    shared_z25 = build_z25_scorer(
        all_lists, all_sets, valid_trans, w_size=25, history_limit=hist_opt
    )

    tab_dec, tab_arena, tab_audit, tab_t1 = st.tabs([
        "🎯 Decyzja",
        "🏟️ Arena 6",
        "🧪 Audyt",
        "📋 Tabela 1",
    ])

    with tab_dec:
        render_prediction_algorithm(
            df_full, valid_trans=valid_trans,
            shared_o7_live=shared_o7_live, shared_z25=shared_z25,
            shared_warmup=shared_warmup, hist_opt=hist_opt,
        )

    with tab_arena:
        render_strategy_arena(
            df_full, valid_trans=valid_trans,
            shared_o7_live=shared_o7_live, shared_z25=shared_z25,
            shared_warmup=shared_warmup,
        )

    with tab_audit:
        render_randomness_audit(df_full, valid_trans=valid_trans)

    with tab_t1:
        st.subheader("📋 Ostatnie 30 losowań Keno (powtórki T ➔ T+1)")
        st.caption("⬜ Kwadrat: trafienie w T+1 | 🔴 Kółko: trafienie z T-1 | 🌙 Przerwy nocne 23:54–06:34 wykluczone")
        components.html(build_recent_draws_html(df_full.tail(30).reset_index(drop=True)), height=540, scrolling=False)


render_v405_mobile_panel()
