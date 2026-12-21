import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import altair as alt
import requests
from bs4 import BeautifulSoup
import re
import math
import datetime
from math import comb, erfc, sqrt

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

st.set_page_config(
    page_title="Panel Keno v4 — Zakresy 3–100 + Diagnostyka Statystyczna",
    layout="wide",
)


# =====================================================================
# STAŁE, CZAS I PRZERWA NOCNA (23:54 – 06:34)
# =====================================================================
RANGES = [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 15, 20, 25, 30, 40, 50, 75, 100]
NIGHT_START_MIN = 23 * 60 + 54   # 23:54 — ostatnie losowanie dnia
MORNING_START_MIN = 6 * 60 + 34  # 06:34 — pierwsze losowanie nowego dnia


def keno_exact_prob(n_pick, hits):
    return comb(20, hits) * comb(50, n_pick - hits) / comb(70, n_pick)


def binom_z_and_p(hits, n, p0):
    if n <= 0:
        return 0.0, 1.0
    se = sqrt(p0 * (1.0 - p0) / n)
    if se <= 0:
        return 0.0, 1.0
    z = (hits / n - p0) / se
    p_val = erfc(abs(z) / sqrt(2.0))
    return z, p_val


def chi2_uniform_test(counts):
    """Test chi-kwadrat zgodności z rozkładem jednostajnym (przybliżenie Wilsona-Hilferty'ego)."""
    counts = np.asarray(counts, dtype=np.float64)
    k = len(counts)
    total = counts.sum()
    if k < 2 or total <= 0:
        return 0.0, 1.0
    expected = total / k
    chi2_stat = float(((counts - expected) ** 2 / expected).sum())
    df_chi = k - 1
    z_approx = ((chi2_stat / df_chi) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df_chi))) / sqrt(2.0 / (9.0 * df_chi))
    p_upper = 0.5 * erfc(z_approx / sqrt(2.0))
    return chi2_stat, float(max(0.0, min(1.0, p_upper)))


THEO_SINGLE = 20.0 / 70.0                             # ~28.57%
THEO_2_2 = keno_exact_prob(2, 2)                      # ~7.87%
THEO_2_GE1 = keno_exact_prob(2, 1) + THEO_2_2         # ~49.28%
THEO_3_3 = keno_exact_prob(3, 3)                      # ~2.08%
THEO_3_2 = keno_exact_prob(3, 2)                      # ~17.35%
THEO_3_GE2 = THEO_3_2 + THEO_3_3                      # ~19.44%
THEO_3_GE1 = keno_exact_prob(3, 1) + THEO_3_GE2       # ~64.19%

FALLBACK_NAMES = {
    "M1_hot20": "M1: Gorące (ost. 20 los., 1–70)",
    "M2_bayes_rep": "M2: Powt. T→T+1 (Bayes z los. T)",
    "M3_cold": "M3: Najdłużej niewidziane (1–70)",
    "M4_cooc": "M4: Korelacja par (współwyst.)",
    "M5_hot_hist": "M5: Najczęstsze w historii",
    "M6_chain": "M6: Łańcuch powtórek (z T-1)",
}
FALLBACK_SHORT = {
    "M1_hot20": "M1 Gorąca20",
    "M2_bayes_rep": "M2 Powt.T→T+1",
    "M3_cold": "M3 Opóźniona",
    "M4_cooc": "M4 Para/Kor.",
    "M5_hot_hist": "M5 GorącaHist",
    "M6_chain": "M6 Łańcuch",
}
FALLBACK_KEYS = list(FALLBACK_NAMES.keys())


def get_poland_now():
    if ZoneInfo is not None:
        try:
            return datetime.datetime.now(ZoneInfo("Europe/Warsaw"))
        except Exception:
            pass
    return datetime.datetime.now()


def parse_time_to_minutes(t_str):
    if not isinstance(t_str, str) or ":" not in t_str:
        return None
    try:
        h, m = map(int, t_str.strip().split(":"))
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        return None
    return None


def is_night_break_active(last_draw_time_str):
    now_pl = get_poland_now()
    now_min = now_pl.hour * 60 + now_pl.minute
    last_min = parse_time_to_minutes(last_draw_time_str)
    clock_in_break = (now_min >= NIGHT_START_MIN) or (now_min < MORNING_START_MIN)
    last_was_closing = (last_min is not None and last_min >= NIGHT_START_MIN)
    return (clock_in_break or last_was_closing), now_pl.strftime("%H:%M")


def compute_valid_transitions(df_in):
    n = len(df_in)
    valid = np.zeros(max(0, n - 1), dtype=bool)
    times = [parse_time_to_minutes(t) for t in df_in["draw_time"].tolist()]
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


# =====================================================================
# POBIERANIE DANYCH Z WYNIKIKENO.PL (DO ~3200 LOSOWAŃ / 14 DNI)
# =====================================================================
@st.cache_data(ttl=60)
def fetch_keno_history(target_draws=3200):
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
    for days_back in range(0, 14):
        target_date = now - datetime.timedelta(days=days_back)
        formatted_date = target_date.strftime("%d-%m-%Y")
        urls.append(f"https://wynikikeno.pl/losowanie/{formatted_date}")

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

                prefix_start = max(0, match.start() - 40)
                prefix_text = full_text[prefix_start:match.start()]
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
                if mnoznik_m:
                    balls_text = block_text[mnoznik_m.end():]
                else:
                    balls_text = re.sub(r"\b[x×✕]\s*\d+\b", "", block_text, flags=re.I)

                balls_text = re.sub(r"\b\d{1,2}:\d{2}\b", "", balls_text)
                found_nums = re.findall(r"\b([0-9]{1,2})\b", balls_text)
                valid_nums = [int(n) for n in found_nums if 1 <= int(n) <= 70]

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
# FUNKCJE STATYSTYCZNE (ODSTĘPY, PROGI, Z-SCORE, STABILNOŚĆ)
# =====================================================================
def compute_gap_stats(hit_bools):
    n = len(hit_bools)
    if n == 0:
        return {"curr": 0, "avg": 0.0, "med": 0.0, "max": 0, "streak": 0, "gt15": 0}
    hit_idx = np.where(hit_bools)[0]
    if len(hit_idx) == 0:
        return {"curr": n, "avg": float(n), "med": float(n), "max": n, "streak": 0, "gt15": 1 if n > 15 else 0}
    curr = int((n - 1) - hit_idx[-1])
    inter = (np.diff(hit_idx) - 1) if len(hit_idx) >= 2 else np.array([], dtype=int)
    all_dry = [int(hit_idx[0])] + [int(x) for x in inter] + [curr]
    avg = float(np.mean(inter)) if len(inter) > 0 else float(curr)
    med = float(np.median(inter)) if len(inter) > 0 else float(curr)
    streak = 0
    for val in reversed(hit_bools):
        if val:
            streak += 1
        else:
            break
    gt15 = sum(1 for g in all_dry if g > 15)
    return {
        "curr": curr,
        "avg": round(avg, 2),
        "med": round(med, 1),
        "max": int(max(all_dry)) if all_dry else 0,
        "streak": streak,
        "gt15": gt15,
    }


def repeat_threshold_for_window(W, selection_mode="threshold"):
    if selection_mode in ("pure_rank", "ewma"):
        return 0
    ws = max(1, W - 1)
    if selection_mode == "lenient":
        return 1
    mean = ws * THEO_SINGLE
    std = sqrt(ws * THEO_SINGLE * (1.0 - THEO_SINGLE))
    return min(ws, max(2, math.ceil(mean + 0.9 * std)))


def calc_score_2(hits_arr, objective="balanced"):
    n = len(hits_arr)
    if n == 0:
        return 0.0
    p2 = float((hits_arr == 2).mean())
    p_ge1 = float((hits_arr >= 1).mean())
    p_s = float(hits_arr.sum() / (2.0 * n))
    if objective == "full":
        return (p2 / THEO_2_2) * 100.0
    if objective == "frequent":
        return (0.75 * (p_ge1 / THEO_2_GE1) + 0.25 * (p2 / THEO_2_2)) * 100.0
    return (0.45 * (p_ge1 / THEO_2_GE1) + 0.35 * (p2 / THEO_2_2) + 0.20 * (p_s / THEO_SINGLE)) * 100.0


def calc_score_3(hits_arr, objective="balanced"):
    n = len(hits_arr)
    if n == 0:
        return 0.0
    p3 = float((hits_arr == 3).mean())
    p_ge2 = float((hits_arr >= 2).mean())
    p_ge1 = float((hits_arr >= 1).mean())
    if objective == "full":
        return (0.65 * (p3 / THEO_3_3) + 0.35 * (p_ge2 / THEO_3_GE2)) * 100.0
    if objective == "frequent":
        return (0.50 * (p_ge1 / THEO_3_GE1) + 0.40 * (p_ge2 / THEO_3_GE2) + 0.10 * (p3 / THEO_3_3)) * 100.0
    return (0.40 * (p_ge2 / THEO_3_GE2) + 0.35 * (p_ge1 / THEO_3_GE1) + 0.25 * (p3 / THEO_3_3)) * 100.0


def summarize_2(hits_arr, objective="balanced"):
    n = len(hits_arr)
    if n == 0:
        return {}
    h2 = (hits_arr == 2)
    h1 = (hits_arr == 1)
    hge1 = (hits_arr >= 1)
    h0 = (hits_arr == 0)
    cnt_2 = int(h2.sum())
    g2 = compute_gap_stats(h2)
    g1 = compute_gap_stats(hge1)
    z2, p2 = binom_z_and_p(cnt_2, n, THEO_2_2)
    mid = n // 2
    h1_half = round(float((hits_arr[:mid] == 2).mean() * 100.0), 2) if mid > 0 else 0.0
    h2_half = round(float((hits_arr[mid:] == 2).mean() * 100.0), 2) if (n - mid) > 0 else 0.0
    return {
        "N": n,
        "Score": round(calc_score_2(hits_arr, objective), 2),
        "Traf_2z2": cnt_2,
        "Pct_2z2": round(float(h2.mean() * 100.0), 2),
        "z_2z2": round(z2, 2),
        "p_2z2": round(p2, 4),
        "I_pol_2z2": h1_half,
        "II_pol_2z2": h2_half,
        "Traf_1z2": int(h1.sum()),
        "Traf_min1z2": int(hge1.sum()),
        "Pct_min1z2": round(float(hge1.mean() * 100.0), 2),
        "Pudla_0z2": int(h0.sum()),
        "Pct_liczb": round(float(hits_arr.sum() / (2.0 * n) * 100.0), 2),
        "Akt_odst_2z2": g2["curr"],
        "Sr_odst_2z2": g2["avg"],
        "Med_odst_2z2": g2["med"],
        "Max_odst_2z2": g2["max"],
        "Susze_gt15": g2["gt15"],
        "Akt_odst_1z2": g1["curr"],
        "Sr_odst_1z2": g1["avg"],
        "Seria_1z2": g1["streak"],
    }


def summarize_3(hits_arr, objective="balanced"):
    n = len(hits_arr)
    if n == 0:
        return {}
    h3 = (hits_arr == 3)
    h2 = (hits_arr == 2)
    hge2 = (hits_arr >= 2)
    hge1 = (hits_arr >= 1)
    h0 = (hits_arr == 0)
    cnt_3 = int(h3.sum())
    g3 = compute_gap_stats(h3)
    g2 = compute_gap_stats(hge2)
    g1 = compute_gap_stats(hge1)
    z3, p3 = binom_z_and_p(cnt_3, n, THEO_3_3)
    mid = n // 2
    h1_half = round(float((hits_arr[:mid] >= 2).mean() * 100.0), 2) if mid > 0 else 0.0
    h2_half = round(float((hits_arr[mid:] >= 2).mean() * 100.0), 2) if (n - mid) > 0 else 0.0
    return {
        "N": n,
        "Score": round(calc_score_3(hits_arr, objective), 2),
        "Traf_3z3": cnt_3,
        "Pct_3z3": round(float(h3.mean() * 100.0), 2),
        "z_3z3": round(z3, 2),
        "p_3z3": round(p3, 4),
        "Traf_2z3": int(h2.sum()),
        "Pct_min2z3": round(float(hge2.mean() * 100.0), 2),
        "I_pol_min2z3": h1_half,
        "II_pol_min2z3": h2_half,
        "Traf_min1z3": int(hge1.sum()),
        "Pct_min1z3": round(float(hge1.mean() * 100.0), 2),
        "Pudla_0z3": int(h0.sum()),
        "Pct_liczb": round(float(hits_arr.sum() / (3.0 * n) * 100.0), 2),
        "Akt_odst_3z3": g3["curr"],
        "Sr_odst_3z3": g3["avg"],
        "Max_odst_3z3": g3["max"],
        "Akt_odst_min2z3": g2["curr"],
        "Sr_odst_min2z3": g2["avg"],
        "Max_odst_min2z3": g2["max"],
        "Seria_min2z3": g2["streak"],
        "Seria_min1z3": g1["streak"],
    }


def choose_extra_ball_idx(method_key, blocked_mask, ctx):
    if method_key == "M1_hot20":
        scores = ctx["hot20"].astype(np.float64).copy()
        scores += ctx["hot_hist"] * 1e-4
    elif method_key == "M2_bayes_rep":
        scores = np.full(70, -1e6, dtype=np.float64)
        act = ctx["cur_act"]
        scores[act] = ctx["bayes_rate"][act]
        if np.all(blocked_mask[act]):
            scores = ctx["hot20"].astype(np.float64).copy()
    elif method_key == "M3_cold":
        scores = ctx["overdue"].astype(np.float64).copy()
    elif method_key == "M4_cooc":
        picked = ctx["picked_indices"]
        if picked:
            scores = ctx["cooc"][picked].sum(axis=0).astype(np.float64)
            scores += ctx["hot_hist"] * 1e-4
        else:
            scores = ctx["hot_hist"].astype(np.float64).copy()
    elif method_key == "M5_hot_hist":
        scores = ctx["hot_hist"].astype(np.float64).copy()
    elif method_key == "M6_chain":
        chain = ctx["chain_act"]
        if len(chain) > 0 and not np.all(blocked_mask[chain]):
            scores = np.full(70, -1e6, dtype=np.float64)
            scores[chain] = ctx["hot50"][chain] + ctx["bayes_rate"][chain] * 0.1
        else:
            scores = ctx["hot20"].astype(np.float64).copy()
    else:
        scores = ctx["hot20"].astype(np.float64).copy()
    scores[blocked_mask] = -1e18
    return int(np.argmax(scores))


def build_picks_for_window(
    t_idx, v_pos, W, nums_mat, P_pos, ewma_mat, history_limit,
    selection_mode, fb_method, base_ctx, need_k=3
):
    win_steps = W - 1
    win_hits = P_pos[v_pos] - P_pos[v_pos - win_steps]
    last2_hits = P_pos[v_pos] - P_pos[max(0, v_pos - 2)]
    last3_hits = P_pos[v_pos] - P_pos[max(0, v_pos - 3)]
    lt_hits = P_pos[v_pos] - P_pos[max(0, v_pos - history_limit)]
    ball_bayes_at_pos = base_ctx["bayes_rate"][nums_mat[t_idx] - 1]
    pos_idx = np.arange(20)

    if selection_mode == "ewma":
        primary = ewma_mat[v_pos]
        order = np.lexsort((pos_idx, -ball_bayes_at_pos, -lt_hits, -win_hits, -primary))
        thr = 0
    else:
        thr = repeat_threshold_for_window(W, selection_mode=selection_mode)
        order = np.lexsort((pos_idx, -ball_bayes_at_pos, -lt_hits, -last3_hits, -win_hits))

    picks = []
    blocked = np.zeros(70, dtype=bool)
    picked_indices = []

    for p in order:
        p = int(p)
        wh = int(win_hits[p])
        if selection_mode in ("threshold", "strict", "lenient") and wh < thr:
            continue
        if selection_mode == "strict" and int(last2_hits[p]) == 0:
            continue
        ball = int(nums_mat[t_idx, p])
        b_i = ball - 1
        if blocked[b_i]:
            continue
        blocked[b_i] = True
        picked_indices.append(b_i)
        if selection_mode == "ewma":
            tag = f"EWMA P{p+1:02d} ({wh}/{win_steps})"
        else:
            tag = f"Powt. P{p+1:02d} ({wh}/{win_steps})"
        picks.append((ball, tag, False))
        if len(picks) == need_k:
            break

    while len(picks) < need_k:
        ctx_step = dict(base_ctx)
        ctx_step["picked_indices"] = picked_indices
        extra_idx = choose_extra_ball_idx(fb_method, blocked, ctx_step)
        blocked[extra_idx] = True
        picked_indices.append(extra_idx)
        picks.append((extra_idx + 1, FALLBACK_SHORT[fb_method], True))

    return picks, thr


# =====================================================================
# GŁÓWNY SILNIK V4 (ZERO PRZECIEKÓW W WALK-FORWARD + ZAKRESY 3..100)
# =====================================================================
@st.cache_data(ttl=60)
def run_v4_engine(
    df_input, history_limit=1500, objective="balanced",
    selection_mode="pure_rank", fb_override="AUTO"
):
    n = len(df_input)
    valid_trans = compute_valid_transitions(df_input)
    excluded_night = int((~valid_trans).sum())

    nums_mat = np.array(df_input["numbers_list"].tolist(), dtype=np.int32)
    draw_ids = df_input["draw_id"].tolist()
    draw_times = df_input["draw_time"].tolist()

    valid_k = np.where(valid_trans)[0]
    nv = len(valid_k)

    available_ranges = [w for w in RANGES if (w - 1) <= max(0, nv - 50)]
    if not available_ranges:
        return None
    max_w = max(available_ranges)

    B = np.zeros((n, 70), dtype=np.int32)
    for r_i in range(n):
        B[r_i, nums_mat[r_i] - 1] = 1
    P_B = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(B, axis=0)])

    H_pos = np.zeros((nv, 20), dtype=np.int32)
    App_num = np.zeros((nv, 70), dtype=np.int32)
    Rep_num = np.zeros((nv, 70), dtype=np.int32)
    for vi, k in enumerate(valid_k):
        rn = nums_mat[k]
        nxt_b = B[k + 1]
        App_num[vi, rn - 1] = 1
        for p in range(20):
            ball = rn[p]
            if nxt_b[ball - 1] == 1:
                H_pos[vi, p] = 1
                Rep_num[vi, ball - 1] = 1

    P_pos = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(H_pos, axis=0)])
    P_app = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(App_num, axis=0)])
    P_rep = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(Rep_num, axis=0)])
    V_pref = np.concatenate([[0], np.cumsum(valid_trans.astype(np.int32))])

    dummy_em = None
    ewma_by_w = {}
    if selection_mode == "ewma":
        for W in available_ranges:
            half_life = max(1.5, (W - 1) / 2.0)
            alpha = 1.0 - math.exp(-math.log(2.0) / half_life)
            em = np.zeros((nv + 1, 20), dtype=np.float32)
            for vi in range(nv):
                em[vi + 1] = (1.0 - alpha) * em[vi] + alpha * H_pos[vi]
            ewma_by_w[W] = em

    eligible_t = [int(k) for k in valid_k if V_pref[k] >= (max_w - 1)]
    eval_indices = eligible_t[-history_limit:]
    num_eval = len(eval_indices)
    if num_eval < 30:
        return None

    # 1. Przyczynowy benchmark 6 metod dodatkowej 1 liczby (ZERO przecieku w WF)
    first_t = eval_indices[0]
    cooc = (B[:first_t].T @ B[:first_t]).astype(np.int32)
    last_seen = np.full(70, -1, dtype=np.int32)
    for r in range(first_t):
        last_seen[nums_mat[r] - 1] = r

    fb_hits = np.zeros((len(FALLBACK_KEYS), num_eval), dtype=np.int32)
    cursor = first_t
    step_contexts = []

    for idx_i, t in enumerate(eval_indices):
        while cursor <= t:
            act_c = nums_mat[cursor] - 1
            cooc[np.ix_(act_c, act_c)] += 1
            last_seen[act_c] = cursor
            cursor += 1

        v_pos = int(V_pref[t])
        cur_act = nums_mat[t] - 1
        prev_act = nums_mat[t - 1] - 1 if (t > 0 and valid_trans[t - 1]) else np.array([], dtype=np.int32)
        chain_act = np.intersect1d(cur_act, prev_act)
        lt_v0 = max(0, v_pos - history_limit)
        app_c = P_app[v_pos] - P_app[lt_v0]
        rep_c = P_rep[v_pos] - P_rep[lt_v0]
        bayes_rate = (rep_c + 10.0 * THEO_SINGLE) / (app_c + 10.0)

        w_anc = min(20, max_w)
        wh_anc = P_pos[v_pos] - P_pos[v_pos - (w_anc - 1)]
        anchor_idx = int(nums_mat[t, int(np.argmax(wh_anc))] - 1)
        blocked_anchor = np.zeros(70, dtype=bool)
        blocked_anchor[anchor_idx] = True

        ctx_eval = {
            "cur_act": cur_act,
            "chain_act": chain_act,
            "bayes_rate": bayes_rate,
            "hot20": P_B[t + 1] - P_B[max(0, t + 1 - 20)],
            "hot50": P_B[t + 1] - P_B[max(0, t + 1 - 50)],
            "hot_hist": P_B[t + 1] - P_B[max(0, t + 1 - history_limit)],
            "overdue": t - last_seen,
            "cooc": cooc,
            "picked_indices": [anchor_idx],
        }
        nxt_b = B[t + 1]
        for fi, fk in enumerate(FALLBACK_KEYS):
            pick_idx = choose_extra_ball_idx(fk, blocked_anchor, ctx_eval)
            fb_hits[fi, idx_i] = int(nxt_b[pick_idx])
        step_contexts.append((t, v_pos))

    fb_pref = np.hstack([np.zeros((len(FALLBACK_KEYS), 1), dtype=np.int32), np.cumsum(fb_hits, axis=1)])

    fb_rows = []
    for fi, fk in enumerate(FALLBACK_KEYS):
        h_arr = fb_hits[fi]
        cnt = int(h_arr.sum())
        pct = float(h_arr.mean() * 100.0)
        z_fb, p_fb = binom_z_and_p(cnt, num_eval, THEO_SINGLE)
        g = compute_gap_stats(h_arr == 1)
        fb_rows.append({
            "key": fk,
            "Short": FALLBACK_SHORT[fk],
            "Metoda": FALLBACK_NAMES[fk],
            "Trafień": cnt,
            "Testów": num_eval,
            "Skuteczność %": round(pct, 2),
            "vs Teoria %": round(pct - THEO_SINGLE * 100.0, 2),
            "z-score": round(z_fb, 2),
            "p-value": round(p_fb, 3),
            "Śr. odstęp": g["avg"],
            "Max odstęp": g["max"],
        })
    df_fb = pd.DataFrame(fb_rows).sort_values(
        by=["Skuteczność %", "Trafień"], ascending=False
    ).reset_index(drop=True)
    best_fb_auto = str(df_fb.iloc[0]["key"])
    active_fb_now = best_fb_auto if fb_override == "AUTO" else fb_override

    # 2. Przebieg wszystkich zakresów (wybór metody dodatkowej wyłącznie na danych < idx_i)
    num_w = len(available_ranges)
    hits2_w = np.zeros((num_w, num_eval), dtype=np.int32)
    hits3_w = np.zeros((num_w, num_eval), dtype=np.int32)
    fb_used_2 = np.zeros(num_w, dtype=np.int32)
    fb_used_3 = np.zeros(num_w, dtype=np.int32)
    logs_2_by_w = {W: [] for W in available_ranges}
    logs_3_by_w = {W: [] for W in available_ranges}

    cooc2 = (B[:first_t].T @ B[:first_t]).astype(np.int32)
    last_seen2 = np.full(70, -1, dtype=np.int32)
    for r in range(first_t):
        last_seen2[nums_mat[r] - 1] = r
    cursor2 = first_t

    for idx_i, (t, v_pos) in enumerate(step_contexts):
        while cursor2 <= t:
            act_c = nums_mat[cursor2] - 1
            cooc2[np.ix_(act_c, act_c)] += 1
            last_seen2[act_c] = cursor2
            cursor2 += 1

        if fb_override != "AUTO":
            step_fb = fb_override
        elif idx_i >= 30:
            step_fb = FALLBACK_KEYS[int(np.argmax(fb_pref[:, idx_i]))]
        else:
            step_fb = "M5_hot_hist"

        cur_act = nums_mat[t] - 1
        prev_act = nums_mat[t - 1] - 1 if (t > 0 and valid_trans[t - 1]) else np.array([], dtype=np.int32)
        chain_act = np.intersect1d(cur_act, prev_act)
        lt_v0 = max(0, v_pos - history_limit)
        app_c = P_app[v_pos] - P_app[lt_v0]
        rep_c = P_rep[v_pos] - P_rep[lt_v0]
        bayes_rate = (rep_c + 10.0 * THEO_SINGLE) / (app_c + 10.0)

        base_ctx = {
            "cur_act": cur_act,
            "chain_act": chain_act,
            "bayes_rate": bayes_rate,
            "hot20": P_B[t + 1] - P_B[max(0, t + 1 - 20)],
            "hot50": P_B[t + 1] - P_B[max(0, t + 1 - 50)],
            "hot_hist": P_B[t + 1] - P_B[max(0, t + 1 - history_limit)],
            "overdue": t - last_seen2,
            "cooc": cooc2,
        }
        nxt_b = B[t + 1]

        for w_i, W in enumerate(available_ranges):
            em = ewma_by_w[W] if selection_mode == "ewma" else dummy_em
            picks3, _ = build_picks_for_window(
                t, v_pos, W, nums_mat, P_pos, em, history_limit,
                selection_mode, step_fb, base_ctx, need_k=3
            )
            picks2 = picks3[:2]
            c2 = sum(int(nxt_b[b - 1]) for b, _, _ in picks2)
            c3 = sum(int(nxt_b[b - 1]) for b, _, _ in picks3)
            hits2_w[w_i, idx_i] = c2
            hits3_w[w_i, idx_i] = c3
            if any(isf for _, _, isf in picks2):
                fb_used_2[w_i] += 1
            if any(isf for _, _, isf in picks3):
                fb_used_3[w_i] += 1
            logs_2_by_w[W].append((t, picks2, c2))
            logs_3_by_w[W].append((t, picks3, c3))

    rows_2, rows_3 = [], []
    for w_i, W in enumerate(available_ranges):
        s2 = summarize_2(hits2_w[w_i], objective)
        s2["Zakres"] = W
        thr_w = repeat_threshold_for_window(W, selection_mode)
        s2["Próg"] = "Top-K" if thr_w == 0 else f">={thr_w}"
        s2["% dod."] = round(fb_used_2[w_i] / num_eval * 100.0, 1)
        rows_2.append(s2)

        s3 = summarize_3(hits3_w[w_i], objective)
        s3["Zakres"] = W
        s3["Próg"] = "Top-K" if thr_w == 0 else f">={thr_w}"
        s3["% dod."] = round(fb_used_3[w_i] / num_eval * 100.0, 1)
        rows_3.append(s3)

    df_ranges_2 = pd.DataFrame(rows_2).sort_values(
        by=["Score", "Pct_min1z2", "Pct_2z2"], ascending=False
    ).reset_index(drop=True)
    df_ranges_2.insert(0, "Rank", range(1, len(df_ranges_2) + 1))

    df_ranges_3 = pd.DataFrame(rows_3).sort_values(
        by=["Score", "Pct_min2z3", "Pct_3z3"], ascending=False
    ).reset_index(drop=True)
    df_ranges_3.insert(0, "Rank", range(1, len(df_ranges_3) + 1))

    best_W_2 = int(df_ranges_2.iloc[0]["Zakres"])
    best_W_3 = int(df_ranges_3.iloc[0]["Zakres"])
    top3_W_2 = [int(x) for x in df_ranges_2["Zakres"].head(min(3, len(available_ranges))).tolist()]
    top3_W_3 = [int(x) for x in df_ranges_3["Zakres"].head(min(3, len(available_ranges))).tolist()]

    # 3. Walk-Forward: Lider #1 vs Konsensus TOP 3 (bez przecieków)
    warmup = min(200, max(30, num_eval // 4))
    wf_len = num_eval - warmup
    wf_h2_single = np.zeros(wf_len, dtype=np.int32)
    wf_h2_top3 = np.zeros(wf_len, dtype=np.int32)
    wf_h3_single = np.zeros(wf_len, dtype=np.int32)
    wf_h3_top3 = np.zeros(wf_len, dtype=np.int32)
    wf_log_2, wf_log_3 = [], []

    p2_2_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum((hits2_w == 2).astype(np.int32), axis=1)])
    p2_ge1_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum((hits2_w >= 1).astype(np.int32), axis=1)])
    p2_s_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum(hits2_w, axis=1)])

    p3_3_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum((hits3_w == 3).astype(np.int32), axis=1)])
    p3_ge2_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum((hits3_w >= 2).astype(np.int32), axis=1)])
    p3_ge1_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum((hits3_w >= 1).astype(np.int32), axis=1)])

    df_ranges_2["p_bonf"] = (df_ranges_2["p_2z2"] * num_w).clip(upper=1.0).round(4)
    df_ranges_3["p_bonf"] = (df_ranges_3["p_3z3"] * num_w).clip(upper=1.0).round(4)

    def vote_consensus(w_list, sc_list, picks_list, need_k):
        scores_b, src_b = {}, {}
        for w_val, sc_val, p_list in zip(w_list, sc_list, picks_list):
            wt = max(0.01, float(sc_val))
            for r_i, (b, _, _) in enumerate(p_list):
                mult = 1.20 if r_i == 0 else (1.05 if r_i == 1 else 0.90)
                scores_b[b] = scores_b.get(b, 0.0) + wt * mult
                src_b.setdefault(b, []).append(f"Z{w_val}")
        ranked = sorted(scores_b.items(), key=lambda x: (-x[1], x[0]))[:need_k]
        return [(b, "Kons. " + "+".join(dict.fromkeys(src_b[b])), False) for b, _ in ranked]

    for j, idx_i in enumerate(range(warmup, num_eval)):
        t_step = eval_indices[idx_i]
        nxt_b = B[t_step + 1]

        r2_2 = p2_2_pref[:, idx_i] / idx_i
        r2_ge1 = p2_ge1_pref[:, idx_i] / idx_i
        r2_s = p2_s_pref[:, idx_i] / (2.0 * idx_i)
        if objective == "full":
            sc2 = r2_2 / THEO_2_2
        elif objective == "frequent":
            sc2 = 0.75 * (r2_ge1 / THEO_2_GE1) + 0.25 * (r2_2 / THEO_2_2)
        else:
            sc2 = 0.45 * (r2_ge1 / THEO_2_GE1) + 0.35 * (r2_2 / THEO_2_2) + 0.20 * (r2_s / THEO_SINGLE)

        ord2 = np.argsort(-sc2)
        chosen_W2 = available_ranges[int(ord2[0])]
        _, p2_s, c2_s = logs_2_by_w[chosen_W2][idx_i]
        wf_h2_single[j] = c2_s

        t3_i2 = ord2[:min(3, num_w)]
        t3_w2 = [available_ranges[int(i)] for i in t3_i2]
        p2_t3 = vote_consensus(t3_w2, [sc2[int(i)] for i in t3_i2], [logs_2_by_w[w][idx_i][1] for w in t3_w2], 2)
        c2_t3 = sum(int(nxt_b[b - 1]) for b, _, _ in p2_t3)
        wf_h2_top3[j] = c2_t3
        wf_log_2.append({
            "Nr": draw_ids[t_step], "Czas": draw_times[t_step], "Zakres": f"Z{chosen_W2}",
            "Typy": ", ".join(f"{b:02d}" for b, _, _ in p2_s),
            "raw_hits": c2_s, "used_fb": any(isf for _, _, isf in p2_s),
        })

        r3_3 = p3_3_pref[:, idx_i] / idx_i
        r3_ge2 = p3_ge2_pref[:, idx_i] / idx_i
        r3_ge1 = p3_ge1_pref[:, idx_i] / idx_i
        if objective == "full":
            sc3 = 0.65 * (r3_3 / THEO_3_3) + 0.35 * (r3_ge2 / THEO_3_GE2)
        elif objective == "frequent":
            sc3 = 0.50 * (r3_ge1 / THEO_3_GE1) + 0.40 * (r3_ge2 / THEO_3_GE2) + 0.10 * (r3_3 / THEO_3_3)
        else:
            sc3 = 0.40 * (r3_ge2 / THEO_3_GE2) + 0.35 * (r3_ge1 / THEO_3_GE1) + 0.25 * (r3_3 / THEO_3_3)

        ord3 = np.argsort(-sc3)
        chosen_W3 = available_ranges[int(ord3[0])]
        _, p3_s, c3_s = logs_3_by_w[chosen_W3][idx_i]
        wf_h3_single[j] = c3_s

        t3_i3 = ord3[:min(3, num_w)]
        t3_w3 = [available_ranges[int(i)] for i in t3_i3]
        p3_t3 = vote_consensus(t3_w3, [sc3[int(i)] for i in t3_i3], [logs_3_by_w[w][idx_i][1] for w in t3_w3], 3)
        c3_t3 = sum(int(nxt_b[b - 1]) for b, _, _ in p3_t3)
        wf_h3_top3[j] = c3_t3
        wf_log_3.append({
            "Nr": draw_ids[t_step], "Czas": draw_times[t_step], "Zakres": f"Z{chosen_W3}",
            "Typy": ", ".join(f"{b:02d}" for b, _, _ in p3_s),
            "raw_hits": c3_s, "used_fb": any(isf for _, _, isf in p3_s),
        })

    wf_stats_2_single = summarize_2(wf_h2_single, objective)
    wf_stats_2_top3 = summarize_2(wf_h2_top3, objective)
    wf_stats_3_single = summarize_3(wf_h3_single, objective)
    wf_stats_3_top3 = summarize_3(wf_h3_top3, objective)

    # 4. Diagnostyka chi-kwadrat (pozycje P01–P20 oraz kule 1–70)
    eval_v_idx = [int(V_pref[t]) for t in eval_indices]
    pos_counts = H_pos[eval_v_idx].sum(axis=0)
    pos_chi2, pos_pval = chi2_uniform_test(pos_counts)
    df_pos_diag = pd.DataFrame([
        {
            "Pozycja": f"P{p+1:02d}",
            "Powtórzeń": int(pos_counts[p]),
            "Skuteczność %": round(int(pos_counts[p]) / num_eval * 100.0, 2),
            "vs 28.57%": round(int(pos_counts[p]) / num_eval * 100.0 - 28.57, 2),
            "z-score": round(binom_z_and_p(int(pos_counts[p]), num_eval, THEO_SINGLE)[0], 2),
        }
        for p in range(20)
    ]).sort_values("Skuteczność %", ascending=False).reset_index(drop=True)

    ball_counts = B[eval_indices].sum(axis=0)
    ball_chi2, ball_pval = chi2_uniform_test(ball_counts)
    df_ball_diag = pd.DataFrame([
        {
            "Liczba": b_i + 1,
            "Wystąpień": int(ball_counts[b_i]),
            "Częstość %": round(int(ball_counts[b_i]) / num_eval * 100.0, 2),
            "vs 28.57%": round(int(ball_counts[b_i]) / num_eval * 100.0 - 28.57, 2),
        }
        for b_i in range(70)
    ]).sort_values("Wystąpień", ascending=False).reset_index(drop=True)

    # 5. Aktualne typy na kolejne losowanie
    while cursor2 <= n - 1:
        act_c = nums_mat[cursor2] - 1
        cooc2[np.ix_(act_c, act_c)] += 1
        last_seen2[act_c] = cursor2
        cursor2 += 1

    t_last = n - 1
    v_pos_last = int(V_pref[t_last])
    cur_act_last = nums_mat[t_last] - 1
    prev_act_last = nums_mat[t_last - 1] - 1 if (t_last > 0 and valid_trans[t_last - 1]) else np.array([], dtype=np.int32)
    chain_last = np.intersect1d(cur_act_last, prev_act_last)
    lt_v0_last = max(0, v_pos_last - history_limit)
    app_last = P_app[v_pos_last] - P_app[lt_v0_last]
    rep_last = P_rep[v_pos_last] - P_rep[lt_v0_last]
    bayes_last = (rep_last + 10.0 * THEO_SINGLE) / (app_last + 10.0)

    base_ctx_last = {
        "cur_act": cur_act_last,
        "chain_act": chain_last,
        "bayes_rate": bayes_last,
        "hot20": P_B[n] - P_B[max(0, n - 20)],
        "hot50": P_B[n] - P_B[max(0, n - 50)],
        "hot_hist": P_B[n] - P_B[max(0, n - history_limit)],
        "overdue": t_last - last_seen2,
        "cooc": cooc2,
    }

    em2_now = ewma_by_w[best_W_2] if selection_mode == "ewma" else dummy_em
    em3_now = ewma_by_w[best_W_3] if selection_mode == "ewma" else dummy_em
    now_picks_2, thr_2_now = build_picks_for_window(
        t_last, v_pos_last, best_W_2, nums_mat, P_pos, em2_now,
        history_limit, selection_mode, active_fb_now, base_ctx_last, need_k=2
    )
    now_picks_3, thr_3_now = build_picks_for_window(
        t_last, v_pos_last, best_W_3, nums_mat, P_pos, em3_now,
        history_limit, selection_mode, active_fb_now, base_ctx_last, need_k=3
    )

    t3_2_picks = [
        build_picks_for_window(
            t_last, v_pos_last, w, nums_mat, P_pos,
            ewma_by_w[w] if selection_mode == "ewma" else dummy_em,
            history_limit, selection_mode, active_fb_now, base_ctx_last, need_k=2
        )[0]
        for w in top3_W_2
    ]
    now_consensus_2 = vote_consensus(top3_W_2, df_ranges_2["Score"].head(len(top3_W_2)).tolist(), t3_2_picks, 2)

    t3_3_picks = [
        build_picks_for_window(
            t_last, v_pos_last, w, nums_mat, P_pos,
            ewma_by_w[w] if selection_mode == "ewma" else dummy_em,
            history_limit, selection_mode, active_fb_now, base_ctx_last, need_k=3
        )[0]
        for w in top3_W_3
    ]
    now_consensus_3 = vote_consensus(top3_W_3, df_ranges_3["Score"].head(len(top3_W_3)).tolist(), t3_3_picks, 3)

    blocked_2_now = np.zeros(70, dtype=bool)
    p2_indices = []
    for b, _, _ in now_picks_2:
        blocked_2_now[b - 1] = True
        p2_indices.append(b - 1)
    ctx_standby = dict(base_ctx_last)
    ctx_standby["picked_indices"] = p2_indices
    standby_extra_ball = choose_extra_ball_idx(active_fb_now, blocked_2_now, ctx_standby) + 1

    return {
        "num_eval": num_eval, "wf_len": wf_len, "excluded_night": excluded_night,
        "available_ranges": available_ranges,
        "df_fb": df_fb, "best_fb_auto": best_fb_auto, "active_fb_now": active_fb_now,
        "df_ranges_2": df_ranges_2, "df_ranges_3": df_ranges_3,
        "best_W_2": best_W_2, "best_W_3": best_W_3,
        "top3_W_2": top3_W_2, "top3_W_3": top3_W_3,
        "thr_2_now": thr_2_now, "thr_3_now": thr_3_now,
        "wf_stats_2_single": wf_stats_2_single, "wf_stats_2_top3": wf_stats_2_top3,
        "wf_stats_3_single": wf_stats_3_single, "wf_stats_3_top3": wf_stats_3_top3,
        "wf_log_2": wf_log_2, "wf_log_3": wf_log_3,
        "now_picks_2": now_picks_2, "now_picks_3": now_picks_3,
        "now_consensus_2": now_consensus_2, "now_consensus_3": now_consensus_3,
        "standby_extra_ball": standby_extra_ball,
        "pos_chi2": round(pos_chi2, 2), "pos_pval": round(pos_pval, 4), "df_pos_diag": df_pos_diag,
        "ball_chi2": round(ball_chi2, 2), "ball_pval": round(ball_pval, 4), "df_ball_diag": df_ball_diag,
    }


# =====================================================================
# HTML I WYKRESY ALTAIR
# =====================================================================
def build_wf_table_html(log_chron, n_pick=2, show_count=200):
    drought_thr = 15 if n_pick == 2 else 60
    enriched, miss_c = [], 0
    for row in log_chron:
        r = dict(row)
        miss_c = 0 if r["raw_hits"] == n_pick else (miss_c + 1)
        r["miss_c"] = miss_c
        enriched.append(r)

    rows_html = []
    for r in reversed(enriched[-show_count:]):
        h, mc = r["raw_hits"], r["miss_c"]
        if h == n_pick:
            tr_bg = "background:rgba(255,46,46,0.26);border-left:4px solid #ff2e2e;"
            badge = f"<span style='background:#ff2e2e;color:#fff;padding:2px 6px;border-radius:8px;font-weight:800;'>{h}/{n_pick}</span>"
            gap_td = "<span style='color:#ff9999;font-weight:bold;'>TRAF!</span>"
        elif n_pick == 3 and h == 2:
            tr_bg = "background:rgba(0,170,255,0.16);border-left:4px solid #00aaff;"
            badge = "<span style='background:#0088cc;color:#fff;padding:2px 6px;border-radius:8px;font-weight:700;'>2/3</span>"
            gap_td = f"<span style='color:#93c5fd;'>{mc}</span>"
        elif mc > drought_thr:
            tr_bg = "background:rgba(245,158,11,0.14);border-left:4px solid #f59e0b;"
            badge = f"<span style='color:#fcd34d;font-weight:bold;'>{h}/{n_pick}</span>"
            gap_td = f"<span style='color:#fbbf24;font-weight:800;'>⚠️ {mc}</span>"
        else:
            tr_bg = "background:#0e1117;border-left:4px solid transparent;"
            badge = f"<span style='color:#9ca3af;'>{h}/{n_pick}</span>"
            gap_td = f"<span style='color:#6b7280;'>{mc}</span>"
        fb_mark = " ➕" if r["used_fb"] else ""
        rows_html.append(
            f"<tr style='{tr_bg}border-bottom:1px solid #1f2430;'>"
            f"<td style='padding:5px 6px;color:#e5e7eb;white-space:nowrap;font-weight:600;'>{r['Nr']}</td>"
            f"<td style='padding:5px 4px;color:#9ca3af;white-space:nowrap;'>{r['Czas']}</td>"
            f"<td style='padding:5px 4px;color:#60a5fa;white-space:nowrap;'>{r['Zakres']}</td>"
            f"<td style='padding:5px 5px;color:#fff;white-space:nowrap;font-weight:700;'>{r['Typy']}{fb_mark}</td>"
            f"<td style='padding:5px 5px;text-align:center;white-space:nowrap;'>{badge}</td>"
            f"<td style='padding:5px 6px;text-align:right;white-space:nowrap;'>{gap_td}</td></tr>"
        )
    return f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#0e1117;color:#e5e7eb;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;font-size:11px;}}
    .wrap{{max-height:460px;overflow:auto;border:1px solid #2d3342;border-radius:8px;}}
    table{{width:100%;border-collapse:collapse;}}
    thead{{position:sticky;top:0;background:#161b26;z-index:10;border-bottom:2px solid #334155;}}
    th{{padding:6px 5px;text-align:left;color:#93c5fd;font-size:11px;white-space:nowrap;}}
    </style></head><body><div class="wrap"><table><thead><tr>
    <th>Nr</th><th>Czas</th><th>Zakres</th><th>Typy (➕=dod.)</th>
    <th style="text-align:center;">Wynik</th><th style="text-align:right;">Odst. {n_pick}/{n_pick}</th>
    </tr></thead><tbody>{''.join(rows_html)}</tbody></table></div></body></html>
    """


def build_recent_draws_html(df_slice):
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
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:25px;height:25px;"
                    f"border:2px solid #fff;border-radius:4px;box-sizing:border-box;'>"
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:19px;height:19px;"
                    f"border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.3);color:#ff5555;font-weight:bold;font-size:10px;'>{n:02d}</span></span>"
                )
            elif is_s:
                c = f"<span style='display:inline-flex;align-items:center;justify-content:center;width:25px;height:25px;border:2px solid #fff;border-radius:4px;background:rgba(255,255,255,0.08);color:#fff;font-weight:bold;font-size:10px;'>{n:02d}</span>"
            elif is_h:
                c = f"<span style='display:inline-flex;align-items:center;justify-content:center;width:23px;height:23px;border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.25);color:#ff5555;font-weight:bold;font-size:10px;'>{n:02d}</span>"
            else:
                c = f"<span style='color:#a8b0c0;font-size:10px;'>{n:02d}</span>"
            cells.append(f"<td style='padding:3px 2px;text-align:center;border-right:1px solid #232731;'>{c}</td>")
        rows.append(
            f"<tr style='border-bottom:1px solid #262a34;'>"
            f"<td style='padding:5px;color:#fff;font-weight:bold;white-space:nowrap;font-size:11px;'>{row['draw_id']}</td>"
            f"<td style='padding:5px;color:#9da3af;white-space:nowrap;font-size:11px;'>{row['draw_time']}</td>"
            f"{''.join(cells)}</tr>"
        )
    return f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#0e1117;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}}
    .wrap{{max-height:500px;overflow:auto;border:1px solid #333945;border-radius:8px;}}
    table{{width:100%;border-collapse:collapse;}}
    thead{{position:sticky;top:0;background:#161922;z-index:10;border-bottom:2px solid #334155;}}
    th{{padding:6px 4px;text-align:left;color:#e6e6e6;font-size:11px;}}
    </style></head><body><div class="wrap"><table><thead><tr>
    <th style="width:70px;">Nr</th><th style="width:46px;">Czas</th>{hdr}
    </tr></thead><tbody>{''.join(rows)}</tbody></table></div></body></html>
    """


def render_score_chart(df_r, title):
    df_c = df_r.copy()
    df_c["Zakres_lbl"] = df_c["Zakres"].apply(lambda w: f"Z{int(w)}")
    sort_lbl = [f"Z{int(w)}" for w in sorted(df_c["Zakres"].tolist())]
    mn = min(92.0, float(df_c["Score"].min()) - 2.0)
    mx = max(108.0, float(df_c["Score"].max()) + 2.0)
    bars = (
        alt.Chart(df_c)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X("Zakres_lbl:N", sort=sort_lbl, title="Zakres", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("Score:Q", title="Score (100 = teoria)", scale=alt.Scale(domain=[mn, mx])),
            color=alt.condition(alt.datum.Score >= 100.0, alt.value("#0099ff"), alt.value("#475569")),
            tooltip=["Zakres:Q", "Score:Q", "% dod.:Q"],
        )
    )
    rule = alt.Chart(pd.DataFrame({"y": [100.0]})).mark_rule(color="#ff4b4b", strokeDash=[5, 4], size=2).encode(y="y:Q")
    return (bars + rule).properties(title=title, height=270)


def render_fb_chart(df_fb_disp):
    mn = max(0.0, float(df_fb_disp["Skuteczność %"].min()) - 1.2)
    mx = float(df_fb_disp["Skuteczność %"].max()) + 1.2
    order_m = df_fb_disp["Metoda"].tolist()
    bars = (
        alt.Chart(df_fb_disp)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            y=alt.Y("Metoda:N", sort=order_m, title=None, axis=alt.Axis(labelLimit=280)),
            x=alt.X("Skuteczność %:Q", title="Skuteczność (%)", scale=alt.Scale(domain=[mn, mx])),
            color=alt.condition(alt.datum["Skuteczność %"] >= 28.57, alt.value("#0099ff"), alt.value("#64748b")),
            tooltip=["Metoda:N", "Skuteczność %:Q", "z-score:Q", "p-value:Q"],
        )
    )
    rule = alt.Chart(pd.DataFrame({"x": [28.57]})).mark_rule(color="#ff4b4b", strokeDash=[5, 4], size=2).encode(x="x:Q")
    return (bars + rule).properties(height=260)


def render_pick_cards(picks_list):
    cols = st.columns(len(picks_list))
    for i, (ball, src, is_fb) in enumerate(picks_list):
        bg = "linear-gradient(135deg,#3b2407,#6b3f08)" if is_fb else "linear-gradient(135deg,#0d253f,#0a4d8c)"
        brd = "#f59e0b" if is_fb else "#00aaff"
        icon = "➕" if is_fb else "🔁"
        with cols[i]:
            st.markdown(
                f"<div style='background:{bg};border:2px solid {brd};border-radius:14px;"
                f"padding:14px 10px;text-align:center;max-width:260px;margin:0 auto;'>"
                f"<div style='font-size:12px;letter-spacing:0.5px;color:#cbd5e1;'>LICZBA #{i+1}</div>"
                f"<div style='font-size:46px;font-weight:800;color:#ffffff;line-height:1.15;margin:2px 0;'>{ball:02d}</div>"
                f"<div style='font-size:13px;font-weight:600;color:#e2e8f0;margin-top:4px;'>{icon} {src}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )


# =====================================================================
# INTERFEJS APLIKACJI V4
# =====================================================================
col_t, col_r = st.columns([3.5, 1])
with col_t:
    st.title("🎯 Algorytm Keno v4: Zakresy 3–100 + Diagnostyka")
with col_r:
    st.write("")
    if st.button("🔄 Odśwież", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

df, status_msg = fetch_keno_history(target_draws=3200)
if df.empty:
    st.error(status_msg)
    st.stop()

last_draw = df.iloc[-1]
night_active, now_pl_str = is_night_break_active(last_draw["draw_time"])
st.caption(f"{status_msg} | Czas PL: **{now_pl_str}** | Przerwa nocna: **23:54 – 06:34**")
st.info(
    f"Ostatnie losowanie: **#{last_draw['draw_id']}** ({last_draw['draw_time']}) | "
    f"Liczby: **{', '.join(f'{n:02d}' for n in last_draw['numbers_list'])}**"
)

if night_active:
    st.warning("🌙 **Trwa przerwa nocna Keno (23:54 – 06:34).** Przejścia nocne są pomijane w obliczeniach.")

ctrl1, ctrl2, ctrl3 = st.columns([1.2, 1.3, 1.3])
with ctrl1:
    history_limit = st.radio(
        "Liczba losowań w historii:",
        options=[3000, 1500, 300, 150],
        index=1,
        horizontal=True,
    )
with ctrl2:
    obj_label = st.selectbox(
        "Cel automatycznego doboru zakresu:",
        options=[
            "Najczęstsze trafienia (zbalansowany)",
            "Maksimum trafień pełnych (2/2 i 3/3)",
            "Maksimum dowolnego trafienia (min. 1/2, min. 2/3)",
        ],
        index=0,
    )
    objective = {
        "Najczęstsze trafienia (zbalansowany)": "balanced",
        "Maksimum trafień pełnych (2/2 i 3/3)": "full",
        "Maksimum dowolnego trafienia (min. 1/2, min. 2/3)": "frequent",
    }[obj_label]
with ctrl3:
    sel_label = st.selectbox(
        "Tryb rankingu pozycji / próg dodatkowej liczby:",
        options=[
            "Czysty ranking Top-K (równe warunki, 0% dod.)",
            "EWMA (wagi wykładnicze świeżości, 0% dod.)",
            "Próg +0,9σ (dodatkowa gdy brak układu)",
            "Ścisły (+0,9σ i trafienie w ost. 2 los.)",
            "Łagodny (dodatkowa tylko przy braku ≥1)",
        ],
        index=0,
    )
    selection_mode = {
        "Czysty ranking Top-K (równe warunki, 0% dod.)": "pure_rank",
        "EWMA (wagi wykładnicze świeżości, 0% dod.)": "ewma",
        "Próg +0,9σ (dodatkowa gdy brak układu)": "threshold",
        "Ścisły (+0,9σ i trafienie w ost. 2 los.)": "strict",
        "Łagodny (dodatkowa tylko przy braku ≥1)": "lenient",
    }[sel_label]

fb_choice_label = st.selectbox(
    "Metoda doboru dodatkowej 1 liczby (przyczynowa bez przecieku):",
    options=["AUTO (przyczynowy lider w każdym kroku)"] + [FALLBACK_NAMES[k] for k in FALLBACK_KEYS],
    index=0,
)
fb_override = "AUTO" if fb_choice_label.startswith("AUTO") else [k for k, v in FALLBACK_NAMES.items() if v == fb_choice_label][0]

eng = run_v4_engine(
    df,
    history_limit=history_limit,
    objective=objective,
    selection_mode=selection_mode,
    fb_override=fb_override,
)
if eng is None:
    st.error("Za mało ciągłych losowań do przeliczenia zakresów.")
    st.stop()

st.caption(
    f"Przeanalizowano **{eng['num_eval']}** ciągłych przejść (żądano: {history_limit}) | "
    f"Zakresy: **{eng['available_ranges']}** | Walk-Forward: **{eng['wf_len']}** kroków | "
    f"Pominięte przerwy nocne / luki: **{eng['excluded_night']}** | "
    f"Metoda dod. teraz: **{FALLBACK_NAMES[eng['active_fb_now']]}**"
)

tab_picks, tab_ranges, tab_fb, tab_diag, tab_draws = st.tabs([
    "🎯 Typy 2 i 3 + WF",
    "📊 Zakresy 3–100",
    "➕ Dodatkowa 1 liczba",
    "🔬 Diagnostyka χ²",
    "📋 Ostatnie 25",
])

with tab_picks:
    pick_mode = st.radio(
        "Źródło wyświetlanych typów:",
        options=["Lider rankingu (#1)", "Konsensus TOP 3 zakresów"],
        index=0,
        horizontal=True,
    )
    use_cons = pick_mode.startswith("Konsensus")

    lbl_2 = (
        "Konsensus " + ", ".join(f"Z{w}" for w in eng["top3_W_2"])
        if use_cons
        else f"Lider Z{eng['best_W_2']}"
    )
    st.subheader(f"🔥 Typ na 2 liczby — {lbl_2}")
    render_pick_cards(eng["now_consensus_2"] if use_cons else eng["now_picks_2"])

    w2s, w2t = eng["wf_stats_2_single"], eng["wf_stats_2_top3"]
    r2b = eng["df_ranges_2"].iloc[0]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("WF Lider #1: 2/2", f"{w2s['Pct_2z2']:.2f}% ({w2s['Traf_2z2']}/{w2s['N']})", delta=f"z={w2s['z_2z2']:+.2f} | p={w2s['p_2z2']:.3f}", delta_color="off")
    m2.metric("WF Konsensus TOP 3: 2/2", f"{w2t['Pct_2z2']:.2f}% ({w2t['Traf_2z2']}/{w2t['N']})", delta=f"min.1/2: {w2t['Pct_min1z2']:.2f}%", delta_color="off")
    m3.metric(f"Z{eng['best_W_2']} (I / II poł. 2/2)", f"{r2b['I_pol_2z2']:.2f}% / {r2b['II_pol_2z2']:.2f}%", delta=f"Całość: {r2b['Pct_2z2']:.2f}% (p_bonf={r2b['p_bonf']:.3f})", delta_color="off")
    m4.metric("WF Odstęp 2/2 (akt / śr)", f"{w2s['Akt_odst_2z2']} / {w2s['Sr_odst_2z2']:.1f}", delta=f"Max: {w2s['Max_odst_2z2']} | >15: {w2s['Susze_gt15']}", delta_color="off")

    st.divider()
    lbl_3 = (
        "Konsensus " + ", ".join(f"Z{w}" for w in eng["top3_W_3"])
        if use_cons
        else f"Lider Z{eng['best_W_3']}"
    )
    st.subheader(f"🔥 Typ na 3 liczby — {lbl_3}")
    render_pick_cards(eng["now_consensus_3"] if use_cons else eng["now_picks_3"])

    w3s, w3t = eng["wf_stats_3_single"], eng["wf_stats_3_top3"]
    r3b = eng["df_ranges_3"].iloc[0]
    n1, n2, n3, n4 = st.columns(4)
    n1.metric("WF Lider #1: 3/3 | ≥2/3", f"{w3s['Pct_3z3']:.2f}% | {w3s['Pct_min2z3']:.2f}%", delta=f"z(3/3)={w3s['z_3z3']:+.2f}", delta_color="off")
    n2.metric("WF Konsensus TOP 3: 3/3 | ≥2/3", f"{w3t['Pct_3z3']:.2f}% | {w3t['Pct_min2z3']:.2f}%", delta=f"min.1/3: {w3t['Pct_min1z3']:.2f}%", delta_color="off")
    n3.metric(f"Z{eng['best_W_3']} (I / II poł. ≥2/3)", f"{r3b['I_pol_min2z3']:.2f}% / {r3b['II_pol_min2z3']:.2f}%", delta=f"3/3: {r3b['Pct_3z3']:.2f}% (p_bonf={r3b['p_bonf']:.3f})", delta_color="off")
    n4.metric("WF Odstęp ≥2/3 (akt / śr)", f"{w3s['Akt_odst_min2z3']} / {w3s['Sr_odst_min2z3']:.1f}", delta=f"Max: {w3s['Max_odst_min2z3']}", delta_color="off")

    st.info(
        f"➕ **Zapasowa 1 liczba (gdy brak układu powtórzeń):** **{eng['standby_extra_ball']:02d}** "
        f"(metoda: **{FALLBACK_NAMES[eng['active_fb_now']]}**)."
    )

    st.divider()
    log_mode = st.radio("Podgląd ostatnich 200 kroków Walk-Forward:", options=["2 liczby", "3 liczby"], horizontal=True)
    if log_mode == "2 liczby":
        components.html(build_wf_table_html(eng["wf_log_2"], n_pick=2, show_count=200), height=480, scrolling=False)
    else:
        components.html(build_wf_table_html(eng["wf_log_3"], n_pick=3, show_count=200), height=480, scrolling=False)

with tab_ranges:
    st.subheader(f"📊 Ranking zakresów 3–100 dla 2 liczb (historia: {eng['num_eval']} przejść)")
    cols_r2 = [
        "Rank", "Zakres", "Próg", "% dod.", "Score",
        "Traf_2z2", "Pct_2z2", "I_pol_2z2", "II_pol_2z2", "z_2z2", "p_bonf",
        "Pct_min1z2", "Pct_liczb", "Akt_odst_2z2", "Sr_odst_2z2", "Max_odst_2z2", "Susze_gt15",
    ]
    st.dataframe(eng["df_ranges_2"][cols_r2], hide_index=True, use_container_width=True, height=480)
    st.altair_chart(render_score_chart(eng["df_ranges_2"], "Score zakresów 3–100 — 2 liczby (linia 100 = teoria)"), use_container_width=True)

    st.divider()
    st.subheader(f"📊 Ranking zakresów 3–100 dla 3 liczb (historia: {eng['num_eval']} przejść)")
    cols_r3 = [
        "Rank", "Zakres", "Próg", "% dod.", "Score",
        "Traf_3z3", "Pct_3z3", "z_3z3", "p_bonf",
        "Traf_2z3", "Pct_min2z3", "I_pol_min2z3", "II_pol_min2z3", "Pct_min1z3",
        "Pct_liczb", "Akt_odst_3z3", "Sr_odst_min2z3",
    ]
    st.dataframe(eng["df_ranges_3"][cols_r3], hide_index=True, use_container_width=True, height=480)
    st.altair_chart(render_score_chart(eng["df_ranges_3"], "Score zakresów 3–100 — 3 liczby (linia 100 = teoria)"), use_container_width=True)

with tab_fb:
    st.subheader("➕ Porównanie 6 metod doboru dodatkowej 1 liczby")
    st.caption(
        f"Testowane przyczynowo na ostatnich **{eng['num_eval']}** ciągłych przejściach (kotwica M4: Z20). "
        f"Wartość teoretyczna: **28,57%** (20/70)."
    )
    df_fb_disp = eng["df_fb"].drop(columns=["key", "Short"])
    st.dataframe(df_fb_disp, hide_index=True, use_container_width=True)
    st.altair_chart(render_fb_chart(df_fb_disp), use_container_width=True)
    st.success(
        f"Aktualny lider na wybranej historii ({eng['num_eval']} przejść): "
        f"**{FALLBACK_NAMES[eng['best_fb_auto']]}** (**{eng['df_fb'].iloc[0]['Skuteczność %']:.2f}%**, "
        f"z={eng['df_fb'].iloc[0]['z-score']:+.2f}, p={eng['df_fb'].iloc[0]['p-value']:.3f})."
    )

with tab_diag:
    st.subheader(f"🔬 Diagnostyka jednorodności χ² (ostatnie {eng['num_eval']} przejść)")
    st.caption("Test χ² weryfikuje, czy rozkład powtórek po pozycjach P01–P20 oraz częstość kul 1–70 odbiegają od losowości (p < 0,05 = odchylenie istotne).")
    d1, d2 = st.columns(2)
    d1.metric("Test χ² pozycji P01–P20 (df=19)", f"χ² = {eng['pos_chi2']:.2f}", delta=f"p-value = {eng['pos_pval']:.4f}", delta_color="off")
    d2.metric("Test χ² kul 1–70 (df=69)", f"χ² = {eng['ball_chi2']:.2f}", delta=f"p-value = {eng['ball_pval']:.4f}", delta_color="off")
    c_d1, c_d2 = st.columns(2)
    with c_d1:
        st.markdown("#### Powtórzenia T→T+1 wg pozycji (P01–P20)")
        st.dataframe(eng["df_pos_diag"], hide_index=True, use_container_width=True, height=430)
    with c_d2:
        st.markdown("#### Częstość kul (1–70)")
        st.dataframe(eng["df_ball_diag"], hide_index=True, use_container_width=True, height=430)

with tab_draws:
    st.subheader("📋 Ostatnie 25 losowań Keno (powtórki T→T+1)")
    st.caption("⬜ Kwadrat: trafienie w T+1 | 🔴 Kółko: trafienie z T-1 (przerwy nocne 23:54–06:34 pominięte)")
    components.html(build_recent_draws_html(df.tail(25).reset_index(drop=True)), height=520, scrolling=False)
