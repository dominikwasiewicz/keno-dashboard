import datetime
import re
from itertools import combinations
from math import comb

import numpy as np
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components
from bs4 import BeautifulSoup

# =====================================================================
# KONFIGURACJA STRONY (MOBILE-FIRST, BEZ WYSUWANIA KLAWIATURY)
# =====================================================================
st.set_page_config(
    page_title="Keno AI Panel v2 (Mobile)",
    page_icon="🎯",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# Stylizacja o wysokim kontraście — czytelna w trybie jasnym i ciemnym
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 0.9rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        max-width: 860px !important;
    }
    .keno-card {
        background: linear-gradient(145deg, #161d2b, #0f141f);
        border: 1px solid #2d384f;
        border-radius: 16px;
        padding: 15px;
        margin-bottom: 12px;
        box-shadow: 0 4px 14px rgba(15, 23, 42, 0.22);
        color: #f1f5f9;
    }
    .signal-bar {
        border-radius: 12px;
        padding: 10px 14px;
        margin-bottom: 12px;
        font-weight: 800;
        font-size: 13.5px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
    }
    .signal-go {
        background: linear-gradient(90deg, #14532d, #166534);
        border: 1.5px solid #22c55e;
        color: #f0fdf4;
    }
    .signal-wait {
        background: linear-gradient(90deg, #422006, #713f12);
        border: 1.5px solid #eab308;
        color: #fefce8;
    }
    .keno-balls-wrap {
        display: flex;
        justify-content: center;
        flex-wrap: wrap;
        gap: 14px;
        margin: 14px 0 10px 0;
    }
    .keno-ball-box {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 4px;
    }
    .keno-ball {
        width: 62px;
        height: 62px;
        border-radius: 50%;
        background: radial-gradient(circle at 30% 30%, #ffe066, #f59f00 68%, #c97a00);
        color: #111827;
        font-size: 26px;
        font-weight: 800;
        display: flex;
        align-items: center;
        justify-content: center;
        box-shadow: 0 6px 16px rgba(245, 159, 0, 0.35), inset 0 -3px 6px rgba(0,0,0,0.25);
        border: 2px solid #fff3bf;
    }
    .keno-ball-vote {
        font-size: 10.5px;
        font-weight: 700;
        padding: 2px 7px;
        border-radius: 999px;
        background: #1e293b;
        color: #cbd5e1;
        border: 1px solid #334155;
    }
    .keno-ball-vote.strong {
        background: #15803d;
        color: #ffffff;
        border-color: #4ade80;
    }
    .pairs-wrap {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 8px;
        margin-top: 10px;
    }
    .pair-chip {
        background: #1e293b;
        border: 1.5px solid #38bdf8;
        border-radius: 10px;
        padding: 6px 12px;
        color: #ffffff;
        font-size: 14px;
        font-weight: 800;
        letter-spacing: 0.5px;
    }
    .pair-chip span {
        color: #7dd3fc;
        font-size: 11px;
        font-weight: 600;
        margin-right: 5px;
    }
    .keno-mini-balls {
        display: flex;
        flex-wrap: wrap;
        gap: 5px;
        margin-top: 8px;
    }
    .keno-mini-ball {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 28px;
        height: 28px;
        border-radius: 7px;
        background: #1e293b;
        border: 1px solid #334155;
        color: #e2e8f0;
        font-size: 12px;
        font-weight: 700;
    }
    .keno-mini-ball.hit {
        background: #0284c7;
        border-color: #38bdf8;
        color: #ffffff;
    }

    /* Czytelne etykiety */
    .badge-pill {
        display: inline-block;
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 700;
        margin-right: 6px;
        margin-bottom: 6px;
        line-height: 1.2;
    }
    .badge-green  { background: #16a34a; color: #ffffff; border: 1px solid #15803d; }
    .badge-blue   { background: #0284c7; color: #ffffff; border: 1px solid #0369a1; }
    .badge-purple { background: #7c3aed; color: #ffffff; border: 1px solid #6d28d9; }
    .badge-amber  { background: #fef08a; color: #713f12; border: 1px solid #ca8a04; }
    .badge-gray   { background: #e2e8f0; color: #334155; border: 1px solid #94a3b8; }
    .badge-red    { background: #dc2626; color: #ffffff; border: 1px solid #b91c1c; }

    /* Sekcje dni i siatka 10 kolumn dla Mapy 100 losowań */
    .session-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        max-width: 560px;
        margin: 10px auto 4px auto;
        padding: 6px 10px;
        border-radius: 8px;
        background: #f1f5f9;
        border: 1px solid #cbd5e1;
        color: #0f172a;
        font-size: 12px;
        font-weight: 700;
    }
    .night-divider {
        max-width: 560px;
        margin: 12px auto 6px auto;
        padding: 6px 12px;
        border-radius: 8px;
        background: #1e1b4b;
        border: 1px solid #4338ca;
        color: #e0e7ff;
        font-size: 12px;
        font-weight: 700;
        text-align: center;
    }
    .gap-divider {
        max-width: 560px;
        margin: 12px auto 6px auto;
        padding: 6px 12px;
        border-radius: 8px;
        background: #7c2d12;
        border: 1px solid #ea580c;
        color: #ffedd5;
        font-size: 12px;
        font-weight: 700;
        text-align: center;
    }
    .hitmap-grid {
        display: grid;
        grid-template-columns: repeat(10, 1fr);
        gap: 5px;
        max-width: 560px;
        margin: 6px auto 10px auto;
    }
    .hitmap-cell {
        position: relative;
        aspect-ratio: 1 / 1;
        border-radius: 8px;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        line-height: 1.05;
        border: 1.5px solid transparent;
        user-select: none;
        box-sizing: border-box;
    }
    .hitmap-cell.sig-dot::after {
        content: "";
        position: absolute;
        top: 3px;
        right: 3px;
        width: 6px;
        height: 6px;
        border-radius: 50%;
        background: #22c55e;
        box-shadow: 0 0 4px rgba(0,0,0,0.45);
    }
    .hitmap-cell.dimmed {
        opacity: 0.25;
    }
    .hm-val {
        font-size: 18px;
        font-weight: 900;
    }
    .hm-sub {
        font-size: 9.5px;
        font-weight: 700;
        margin-top: 2px;
        opacity: 0.88;
    }
    .hm-idx { display: none; }
    .hm-time { display: inline; }

    .hm-0 { background: #e2e8f0; color: #475569; border-color: #cbd5e1; }
    .hm-1 { background: #fef08a; color: #713f12; border-color: #eab308; }
    .hm-2 { background: #0284c7; color: #ffffff; border-color: #0369a1; box-shadow: 0 2px 6px rgba(2, 132, 199, 0.35); }
    .hm-3 { background: #16a34a; color: #ffffff; border-color: #15803d; box-shadow: 0 2px 7px rgba(22, 163, 74, 0.40); }

    @media (max-width: 520px) {
        .keno-ball { width: 54px; height: 54px; font-size: 22px; }
        .hitmap-grid { gap: 4px; }
        .hitmap-cell { border-radius: 6px; }
        .hm-val { font-size: 14px; }
        .hm-sub { font-size: 8.5px; margin-top: 1px; }
        .hm-time { display: none; }
        .hm-idx { display: inline; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =====================================================================
# 1. POBIERANIE HISTORII LOSOWAŃ (DO 1450, ABY OCENIĆ 1200 DZIENNYCH)
# =====================================================================
@st.cache_data(ttl=90, show_spinner=False)
def fetch_keno_full_history(target_draws: int = 1450):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    }
    session = requests.Session()
    session.headers.update(headers)

    records = []
    seen_ids = set()

    urls = ["https://wynikikeno.pl/"]
    now = datetime.datetime.now()
    for days_back in range(0, 10):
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
                prefix_text = full_text[prefix_start : match.start()]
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
                    balls_text = block_text[mnoznik_m.end() :]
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
                        rec[f"pos_{i + 1}"] = keno_sorted[i]
                    records.append(rec)

        except Exception:
            continue

    if records:
        df = pd.DataFrame(records)
        df["nr_int"] = pd.to_numeric(df["draw_id"], errors="coerce")
        df = df.sort_values(by="nr_int").drop(columns=["nr_int"]).reset_index(drop=True)
        return df, f"🟢 Załadowano {len(df)} losowań Keno"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych z wynikikeno.pl."


# =====================================================================
# 2. WYKRYWANIE PRZERW NOCNYCH (23:54–06:34) I LUK W DRAW_ID
# =====================================================================
def _parse_hhmm(time_str: str):
    if not isinstance(time_str, str):
        return None
    m = re.match(r"^(\d{1,2}):(\d{2})$", time_str.strip())
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return hh * 60 + mm
    return None


def analyze_sessions(draw_ids: tuple, draw_times: tuple):
    n = len(draw_ids)
    valid_trans = np.ones(max(n - 1, 0), dtype=bool)
    break_reasons = [""] * max(n - 1, 0)
    session_ids = np.zeros(n, dtype=np.int32)

    curr_session = 0
    for t in range(n - 1):
        try:
            id_diff = int(draw_ids[t + 1]) - int(draw_ids[t])
        except ValueError:
            id_diff = 1

        m_curr = _parse_hhmm(draw_times[t])
        m_next = _parse_hhmm(draw_times[t + 1])

        is_night = False
        is_gap = id_diff != 1

        if m_curr is not None and m_next is not None:
            dt = m_next - m_curr
            if dt < 0:
                is_night = True
            elif dt > 45:
                is_gap = True

        if is_night:
            valid_trans[t] = False
            break_reasons[t] = "night"
            curr_session += 1
        elif is_gap:
            valid_trans[t] = False
            break_reasons[t] = "gap"
            curr_session += 1

        session_ids[t + 1] = curr_session

    return valid_trans, break_reasons, session_ids


# =====================================================================
# 3. MATEMATYKA TEORETYCZNA (PUNKT ODNIESIENIA)
# =====================================================================
def theoretical_keno_baseline(k_pick: int, max_wait: int = 10) -> dict:
    def p_exact(m: int) -> float:
        if m < 0 or m > k_pick:
            return 0.0
        return comb(20, m) * comb(50, k_pick - m) / comb(70, k_pick)

    p_doublet = sum(p_exact(m) for m in range(2, k_pick + 1))
    p_triple = sum(p_exact(m) for m in range(3, k_pick + 1)) if k_pick >= 3 else 0.0
    p_at_least_1 = 1.0 - p_exact(0)
    p_doublet_in_10 = 1.0 - (1.0 - p_doublet) ** max_wait
    expected_gap = (1.0 / p_doublet) if p_doublet > 0 else 999.0

    return {
        "p_doublet_pct": p_doublet * 100.0,
        "p_triple_pct": p_triple * 100.0,
        "p_ge1_pct": p_at_least_1 * 100.0,
        "p_doublet_in_10_pct": p_doublet_in_10 * 100.0,
        "expected_gap": expected_gap,
    }


# =====================================================================
# 4. SILNIK STRATEGII (REMISY, ZGODNOŚĆ MODELI, SERIE, P90)
# =====================================================================
BASE_STRATEGIES = [
    "Pozycje T+1",
    "Gorące (EWMA)",
    "Opóźnione (Cold Gap)",
    "Łańcuch Markowa",
    "Pakiety Par (Ko-wyst.)",
]

STRATEGY_DESCRIPTIONS = {
    "Pozycje T+1": (
        "Stabilizacja pozycji z inteligentnym rozstrzyganiem remisów: przy równej liczbie "
        "trafień T+1 wygrywa pozycja ze świeższym trafieniem i mocniejszym ko-występowaniem."
    ),
    "Gorące (EWMA)": (
        "Wykładnicza średnia ważona częstotliwości — najświeższe losowania w oknie "
        "mają wyższą wagę niż starsze (momentum gorących liczb)."
    ),
    "Opóźnione (Cold Gap)": (
        "Regresja do średniej: szuka liczb o najdłuższej przerwie od ostatniego "
        "wystąpienia i największym deficycie w bieżącym oknie."
    ),
    "Łańcuch Markowa": (
        "Analiza przejść T → T+1 (tylko w obrębie jednego dnia): szuka liczb "
        "najczęściej wypadających bezpośrednio po zestawie z ostatniego losowania."
    ),
    "Pakiety Par (Ko-wyst.)": (
        "Analiza współwystępowania: wyszukuje pary (i pasującą 3./4. liczbę), "
        "które najczęściej trafiały wspólnie w tym samym losowaniu w badanym oknie."
    ),
    "Hybryda (Zespół)": (
        "Głosowanie ważone łączące 4 komplementarne modele (Pozycje T+1, EWMA, "
        "Łańcuch Markowa i Pakiety Par) — wybiera liczby z najsilniejszym konsensusem."
    ),
}

WINDOWS_TO_TEST = [10, 15, 20, 30, 50, 100]


def _top_k_indices(scores_1d: np.ndarray, k: int) -> np.ndarray:
    idx = np.argsort(-scores_1d, kind="mergesort")[:k]
    return np.sort(idx)


def _select_cooccurrence_k(cooc_mat: np.ndarray, freq_vec: np.ndarray, k: int) -> np.ndarray:
    mat = cooc_mat.copy()
    np.fill_diagonal(mat, -1)
    flat_idx = int(np.argmax(mat))
    a, b = divmod(flat_idx, 70)
    chosen = [a, b]
    while len(chosen) < k:
        affinity = mat[chosen].sum(axis=0).astype(np.float64) + 1e-4 * freq_vec
        for c in chosen:
            affinity[c] = -1e9
        nxt = int(np.argmax(affinity))
        chosen.append(nxt)
    return np.sort(np.array(chosen, dtype=np.int32))


def _prepare_matrices(numbers_lists: list, valid_trans: np.ndarray):
    n_draws = len(numbers_lists)
    P = np.array(numbers_lists, dtype=np.int32) - 1
    B = np.zeros((n_draws, 70), dtype=np.int32)
    rows = np.repeat(np.arange(n_draws), 20)
    B[rows, P.ravel()] = 1

    # R_pos[t, p] = 1 wyłącznie dla ciągłych przejść dziennych
    R_pos = np.zeros((max(n_draws - 1, 0), 20), dtype=np.int32)
    if n_draws > 1:
        next_rows = np.repeat(np.arange(1, n_draws), 20)
        raw_r = B[next_rows, P[:-1].ravel()].reshape(n_draws - 1, 20)
        R_pos = raw_r * valid_trans[:, None].astype(np.int32)

    # Świeżość trafień pozycji (EWMA po R_pos) do inteligentnego rozstrzygania remisów
    ewma_R = np.zeros((n_draws, 20), dtype=np.float64)
    alpha_r = 0.22
    for t in range(1, n_draws):
        if valid_trans[t - 1]:
            ewma_R[t] = alpha_r * R_pos[t - 1] + (1.0 - alpha_r) * ewma_R[t - 1]
        else:
            ewma_R[t] = ewma_R[t - 1] * 0.85

    gaps = np.zeros((n_draws, 70), dtype=np.int32)
    curr_gap = np.zeros(70, dtype=np.int32)
    for t in range(n_draws):
        curr_gap = np.where(B[t] == 1, 0, curr_gap + 1)
        gaps[t] = curr_gap

    return B, P, R_pos, ewma_R, gaps


def _apply_hold_series(
    raw_preds_all: np.ndarray,
    target_B: np.ndarray,
    eval_session_ids: np.ndarray,
    latest_session_id: int,
    eval_target_ids: list,
    hold_n: int,
):
    """
    Symuluje tryb gry serią (blokada tych samych liczb na hold_n losowań
    lub do trafienia dubletu >=2, z resetem na końcu sesji dziennej).
    """
    n_eval, k_pick = raw_preds_all.shape[0] - 1, raw_preds_all.shape[1]
    if hold_n <= 1 or n_eval == 0:
        pred_eval = raw_preds_all[:-1]
        row_idx = np.repeat(np.arange(n_eval), k_pick)
        hits = (
            target_B[row_idx, pred_eval.ravel()].reshape(n_eval, k_pick).sum(axis=1)
            if n_eval > 0
            else np.array([], dtype=np.int32)
        )
        live_pick = (raw_preds_all[-1] + 1).tolist()
        return pred_eval, hits, live_pick, {
            "mode_hold": 1,
            "step": 1,
            "locked": False,
            "locked_from_id": "",
        }

    eff_preds = np.zeros((n_eval, k_pick), dtype=np.int32)
    eff_hits = np.zeros(n_eval, dtype=np.int32)

    curr_pick = None
    steps_used = 0
    locked_from = ""
    prev_sess = -1

    for i in range(n_eval):
        sess = int(eval_session_ids[i])
        if sess != prev_sess or curr_pick is None or steps_used >= hold_n:
            curr_pick = raw_preds_all[i].copy()
            steps_used = 0
            locked_from = eval_target_ids[i]
            prev_sess = sess

        eff_preds[i] = curr_pick
        h = int(target_B[i, curr_pick].sum())
        eff_hits[i] = h
        steps_used += 1

        if h >= 2:
            curr_pick = None
            steps_used = 0

    if int(latest_session_id) != prev_sess or curr_pick is None or steps_used >= hold_n:
        live_pick = (raw_preds_all[-1] + 1).tolist()
        series_state = {
            "mode_hold": hold_n,
            "step": 1,
            "locked": False,
            "locked_from_id": "Nowa seria",
        }
    else:
        live_pick = (curr_pick + 1).tolist()
        series_state = {
            "mode_hold": hold_n,
            "step": steps_used + 1,
            "locked": True,
            "locked_from_id": locked_from,
        }

    return eff_preds, eff_hits, live_pick, series_state


def _compute_metrics(
    hits_arr: np.ndarray,
    session_ids_arr: np.ndarray,
    k_pick: int,
    max_wait: int = 10,
    latest_session_id: int = None,
) -> dict:
    """
    Oblicza metryki w izolowanych sesjach dziennych.
    Indeks Jakości korzysta z 90. percentyla przerw (P90) zamiast pojedynczego
    ekstremalnego max_dry oraz uwzględnia stabilność z ostatnich 300 losowań.
    """
    n = len(hits_arr)
    if n == 0:
        return {
            "eval_draws": 0,
            "doublet_count": 0,
            "doublet_pct": 0.0,
            "recent300_pct": 0.0,
            "triple_count": 0,
            "triple_pct": 0.0,
            "ge1_pct": 0.0,
            "win10_pct": 0.0,
            "win10_count": 0,
            "cycles_le10_pct": 0.0,
            "p90_dry": 0.0,
            "max_dry_streak": 0,
            "avg_gap": 0.0,
            "current_dry_streak": 0,
            "is_fresh_day": False,
            "pair_coupons_won": 0,
            "quality_score": 0.0,
        }

    is_doublet = hits_arr >= 2
    doublet_count = int(is_doublet.sum())
    doublet_pct = doublet_count / n * 100.0
    recent_slice = is_doublet[-min(300, n) :]
    recent300_pct = float(recent_slice.mean() * 100.0)
    triple_count = int((hits_arr >= 3).sum()) if k_pick >= 3 else 0
    triple_pct = (triple_count / n * 100.0) if k_pick >= 3 else 0.0
    ge1_pct = float((hits_arr >= 1).mean() * 100.0)

    # Ile wygranych kuponów 2/2 dał rozpis na wszystkie pary (C(h, 2) dla h >= 2)
    pair_coupons_won = int(np.sum(np.where(hits_arr >= 2, hits_arr * (hits_arr - 1) // 2, 0)))

    change_pts = np.flatnonzero(np.diff(session_ids_arr) != 0) + 1
    boundaries = np.concatenate(([0], change_pts, [n]))

    total_win10 = 0
    hit_win10 = 0
    all_waits = []
    all_dry_streaks = []

    for b_idx in range(len(boundaries) - 1):
        s_start, s_end = int(boundaries[b_idx]), int(boundaries[b_idx + 1])
        seg_dbl = is_doublet[s_start:s_end]
        seg_len = len(seg_dbl)

        if seg_len >= max_wait:
            cs = np.concatenate(([0], np.cumsum(seg_dbl.astype(np.int32))))
            w_sums = cs[max_wait:] - cs[:-max_wait]
            total_win10 += len(w_sums)
            hit_win10 += int((w_sums >= 1).sum())

        hit_indices = np.flatnonzero(seg_dbl)
        if len(hit_indices) == 0:
            all_dry_streaks.append(seg_len)
        else:
            first_wait = int(hit_indices[0] + 1)
            between = [int(d) for d in np.diff(hit_indices)] if len(hit_indices) > 1 else []
            all_waits.extend([first_wait] + between)

            tail_dry = int(seg_len - 1 - hit_indices[-1])
            all_dry_streaks.extend([int(hit_indices[0])] + [d - 1 for d in between] + [tail_dry])

    if total_win10 > 0:
        win10_pct = hit_win10 / total_win10 * 100.0
    else:
        win10_pct = 100.0 if doublet_count > 0 else 0.0

    if all_waits:
        cycles_le10_pct = sum(1 for w in all_waits if w <= max_wait) / len(all_waits) * 100.0
        avg_gap = float(np.mean(all_waits))
    else:
        cycles_le10_pct = 0.0
        avg_gap = float(max(all_dry_streaks)) if all_dry_streaks else float(n)

    max_dry = int(max(all_dry_streaks)) if all_dry_streaks else 0
    p90_dry = float(np.percentile(all_dry_streaks, 90)) if all_dry_streaks else 0.0

    is_fresh_day = (latest_session_id is not None) and (int(session_ids_arr[-1]) != int(latest_session_id))
    if is_fresh_day:
        current_dry = 0
    else:
        last_start = int(boundaries[-2])
        last_seg = is_doublet[last_start:n]
        last_hits = np.flatnonzero(last_seg)
        current_dry = int(len(last_seg) - 1 - last_hits[-1]) if len(last_hits) > 0 else len(last_seg)

    # Naprawiony Indeks Jakości: dominuje trafność dubletu, powtarzalność w oknach 10 los.,
    # forma z ostatnich 300 losowań oraz 90. percentyl przerw P90
    p90_penalty = max(0.0, (p90_dry - max_wait) * 0.25)
    quality_score = (
        doublet_pct * 3.0
        + recent300_pct * 0.6
        + win10_pct * 0.45
        + cycles_le10_pct * 0.20
        + triple_pct * 1.2
        - p90_penalty
    )

    return {
        "eval_draws": n,
        "doublet_count": doublet_count,
        "doublet_pct": doublet_pct,
        "recent300_pct": recent300_pct,
        "triple_count": triple_count,
        "triple_pct": triple_pct,
        "ge1_pct": ge1_pct,
        "win10_pct": win10_pct,
        "win10_count": total_win10,
        "cycles_le10_pct": cycles_le10_pct,
        "p90_dry": p90_dry,
        "max_dry_streak": max_dry,
        "avg_gap": avg_gap,
        "current_dry_streak": current_dry,
        "is_fresh_day": is_fresh_day,
        "pair_coupons_won": pair_coupons_won,
        "quality_score": quality_score,
    }


@st.cache_data(ttl=90, show_spinner=False)
def run_full_backtest(
    numbers_tuple: tuple,
    draw_ids_tuple: tuple,
    draw_times_tuple: tuple,
    k_pick: int = 3,
    target_eval_draws: int = 1200,
    max_wait: int = 10,
    hold_n: int = 1,
):
    """
    Bezwyciekowy backtest (walk-forward) w izolowanych sesjach dziennych z:
    - inteligentnym rozstrzyganiem remisów w Pozycje T+1,
    - obliczaniem macierzy zgodności 5 modeli bazowych (głosy w TOP-5 każdego modelu),
    - obsługą trybu gry serią (hold_n = 1, 5 lub 10 losowań),
    - naprawionym Indeksem Jakości (90. percentyl przerw P90).
    """
    numbers_lists = [list(x) for x in numbers_tuple]
    n_draws = len(numbers_lists)

    valid_trans, break_reasons, session_ids = analyze_sessions(draw_ids_tuple, draw_times_tuple)
    B, P, R_pos, ewma_R, gaps = _prepare_matrices(numbers_lists, valid_trans)

    available_windows = [w for w in WINDOWS_TO_TEST if w < n_draws - 20]
    if not available_windows:
        available_windows = [max(5, n_draws // 4)]
    max_w = max(available_windows)

    min_start = max_w + 1
    if n_draws - 2 < min_start:
        min_start = max(1, available_windows[0] + 1)

    candidate_ts = np.arange(min_start, n_draws - 1, dtype=np.int32)
    valid_candidate_ts = candidate_ts[valid_trans[candidate_ts]]

    if len(valid_candidate_ts) > target_eval_draws:
        eval_ts = valid_candidate_ts[-target_eval_draws:]
    else:
        eval_ts = valid_candidate_ts

    n_eval = len(eval_ts)

    if n_eval > 0:
        span_start = int(eval_ts[0])
        span_end = int(eval_ts[-1])
        span_reasons = break_reasons[span_start : span_end + 1]
        excluded_nights = sum(1 for r in span_reasons if r == "night")
        excluded_gaps = sum(1 for r in span_reasons if r == "gap")
    else:
        excluded_nights, excluded_gaps = 0, 0

    eval_target_indices = eval_ts + 1
    eval_target_ids = [draw_ids_tuple[i] for i in eval_target_indices]
    eval_session_ids = session_ids[eval_target_indices]
    latest_session_id = int(session_ids[-1])

    cs_B = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(B, axis=0)])
    cs_R = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(R_pos, axis=0)])

    all_pred_ts = np.append(eval_ts, n_draws - 1)
    n_all_pred = len(all_pred_ts)

    B_f32 = B.astype(np.float32)
    overlap_mat = B_f32 @ B_f32.T
    valid_trans_f32 = valid_trans.astype(np.float32)

    target_B = B[eval_target_indices]
    summary_rows = []
    details_store = {}
    votes_store = {}

    for W in available_windows:
        alpha = 2.0 / (W + 1.0)
        ewma_all = np.zeros((n_draws, 70), dtype=np.float64)
        ewma_all[0] = B[0]
        for t in range(1, n_draws):
            ewma_all[t] = alpha * B[t] + (1.0 - alpha) * ewma_all[t - 1]

        preds = {name: np.zeros((n_all_pred, k_pick), dtype=np.int32) for name in STRATEGY_DESCRIPTIONS}
        votes_mat = np.zeros((n_all_pred, 70), dtype=np.int8)

        t0 = int(all_pred_ts[0])
        init_win = B[t0 - W + 1 : t0 + 1]
        cooc = (init_win.T @ init_win).astype(np.int32)
        prev_t = t0

        for idx_p, t in enumerate(all_pred_ts):
            t = int(t)
            if t > prev_t:
                for step_t in range(prev_t + 1, t + 1):
                    v_add = B[step_t]
                    v_rem = B[step_t - W]
                    cooc += np.outer(v_add, v_add) - np.outer(v_rem, v_rem)
                prev_t = t

            win_freq = (cs_B[t + 1] - cs_B[t + 1 - W]).astype(np.float64)
            cooc_no_diag = cooc.copy()
            np.fill_diagonal(cooc_no_diag, 0)
            cooc_deg = cooc_no_diag.max(axis=1).astype(np.float64)
            cooc_n = cooc_deg / (cooc_deg.max() + 1e-6)

            # --- S1: Pozycje T+1 z INTELIGENTNYM rozstrzyganiem remisów ---
            r_start = max(0, t - (W - 1))
            pos_hits = (cs_R[t] - cs_R[r_start]).astype(np.float64)
            ball_cooc_bonus = cooc_n[P[t]]
            pos_composite = pos_hits + 0.05 * ewma_R[t] + 0.001 * ball_cooc_bonus
            pos_order = np.argsort(-pos_composite, kind="mergesort")
            preds["Pozycje T+1"][idx_p] = np.sort(P[t, pos_order[:k_pick]])
            top5_s1 = P[t, pos_order[:5]]

            # --- S2: Gorące (EWMA) ---
            ewma_scores = ewma_all[t]
            ewma_order = np.argsort(-ewma_scores, kind="mergesort")
            preds["Gorące (EWMA)"][idx_p] = np.sort(ewma_order[:k_pick])
            top5_s2 = ewma_order[:5]

            # --- S3: Opóźnione (Cold Gap) ---
            expected_f = W * (20.0 / 70.0)
            deficit = np.maximum(0.0, expected_f - win_freq)
            gap_norm = gaps[t].astype(np.float64) / (np.max(gaps[t]) + 1e-6)
            def_norm = deficit / (np.max(deficit) + 1e-6)
            cold_scores = gap_norm * 0.65 + def_norm * 0.35
            cold_order = np.argsort(-cold_scores, kind="mergesort")
            preds["Opóźnione (Cold Gap)"][idx_p] = np.sort(cold_order[:k_pick])
            top5_s3 = cold_order[:5]

            # --- S4: Łańcuch Markowa (wyłącznie dzienne przejścia) ---
            m_start = max(0, t - W)
            w_overlap = overlap_mat[t, m_start:t] * valid_trans_f32[m_start:t]
            markov_scores = w_overlap @ B_f32[m_start + 1 : t + 1]
            markov_order = np.argsort(-markov_scores, kind="mergesort")
            preds["Łańcuch Markowa"][idx_p] = np.sort(markov_order[:k_pick])
            top5_s4 = markov_order[:5]

            # --- S5: Pakiety Par (Ko-występowanie) ---
            s5_top5 = _select_cooccurrence_k(cooc, win_freq, max(5, k_pick))
            preds["Pakiety Par (Ko-wyst.)"][idx_p] = _select_cooccurrence_k(cooc, win_freq, k_pick)
            top5_s5 = s5_top5[:5]

            # Głosy zgodności 5 niezależnych modeli bazowych (0..5 na każdą liczbę)
            votes_mat[idx_p, top5_s1] += 1
            votes_mat[idx_p, top5_s2] += 1
            votes_mat[idx_p, top5_s3] += 1
            votes_mat[idx_p, top5_s4] += 1
            votes_mat[idx_p, top5_s5] += 1

            # --- S6: Hybryda (Zespół) ---
            pos_70 = np.zeros(70, dtype=np.float64)
            pos_70[P[t]] = pos_composite
            pos_70 /= (pos_70.max() + 1e-6)

            ewma_n = ewma_scores / (ewma_scores.max() + 1e-6)
            markov_n = markov_scores.astype(np.float64) / (float(markov_scores.max()) + 1e-6)

            ensemble_scores = 0.30 * pos_70 + 0.25 * ewma_n + 0.25 * markov_n + 0.20 * cooc_n
            preds["Hybryda (Zespół)"][idx_p] = _top_k_indices(ensemble_scores, k_pick)

        votes_store[W] = votes_mat

        for strat_name in STRATEGY_DESCRIPTIONS:
            eff_preds, hits_per_draw, next_pick, series_state = _apply_hold_series(
                raw_preds_all=preds[strat_name],
                target_B=target_B,
                eval_session_ids=eval_session_ids,
                latest_session_id=latest_session_id,
                eval_target_ids=eval_target_ids,
                hold_n=hold_n,
            )

            if n_eval > 0:
                row_idx_e = np.repeat(np.arange(n_eval), k_pick)
                eval_pick_votes = votes_mat[:-1][row_idx_e, eff_preds.ravel()].reshape(n_eval, k_pick)
                balls_with_ge2 = (eval_pick_votes >= 2).sum(axis=1)
                max_ball_votes = eval_pick_votes.max(axis=1)
                total_votes = eval_pick_votes.sum(axis=1)
                # Skalibrowany próg Sygnału WEJŚCIA zależnie od liczby typowanych kul (2, 3 lub 4)
                if k_pick == 2:
                    signal_mask = (balls_with_ge2 >= 2) | (max_ball_votes >= 3)
                elif k_pick == 3:
                    signal_mask = (total_votes >= 6) & (balls_with_ge2 >= 2)
                else:
                    signal_mask = (total_votes >= 9) & (balls_with_ge2 >= 3)
            else:
                eval_pick_votes = np.zeros((0, k_pick), dtype=np.int8)
                signal_mask = np.zeros(0, dtype=bool)

            live_idx_arr = np.array(next_pick, dtype=np.int32) - 1
            live_votes = votes_mat[-1, live_idx_arr].tolist()
            lv_ge2 = sum(1 for v in live_votes if v >= 2)
            lv_sum = sum(live_votes)
            if k_pick == 2:
                live_signal = (lv_ge2 >= 2) or (max(live_votes) >= 3)
            elif k_pick == 3:
                live_signal = (lv_sum >= 6) and (lv_ge2 >= 2)
            else:
                live_signal = (lv_sum >= 9) and (lv_ge2 >= 3)

            metrics = _compute_metrics(
                hits_arr=hits_per_draw,
                session_ids_arr=eval_session_ids,
                k_pick=k_pick,
                max_wait=max_wait,
                latest_session_id=latest_session_id,
            )

            sig_cnt = int(signal_mask.sum())
            sig_dbl_pct = float((hits_per_draw[signal_mask] >= 2).mean() * 100.0) if sig_cnt > 0 else 0.0
            metrics["signal_draws"] = sig_cnt
            metrics["signal_pct_draws"] = (sig_cnt / n_eval * 100.0) if n_eval > 0 else 0.0
            metrics["signal_doublet_pct"] = sig_dbl_pct

            summary_rows.append(
                {
                    "System": strat_name,
                    "Zakres (W)": W,
                    "Dublety (≥2)": metrics["doublet_count"],
                    "Trafność %": round(metrics["doublet_pct"], 2),
                    "Ost. 300 %": round(metrics["recent300_pct"], 1),
                    "Sygnał WEJ. %": round(sig_dbl_pct, 1),
                    "Okno ≤10 %": round(metrics["win10_pct"], 1),
                    "P90 przerwy": round(metrics["p90_dry"], 1),
                    "Maks. przerwa": metrics["max_dry_streak"],
                    "Trójki (3/3)": metrics["triple_count"],
                    "Indeks Jakości": round(metrics["quality_score"], 2),
                }
            )
            details_store[(strat_name, W)] = {
                "hits": hits_per_draw,
                "preds_eval": eff_preds + 1,
                "next_pick": next_pick,
                "metrics": metrics,
                "signal_mask": signal_mask,
                "live_votes": live_votes,
                "live_signal": live_signal,
                "series_state": series_state,
            }

    df_summary = (
        pd.DataFrame(summary_rows)
        .sort_values(by=["Indeks Jakości", "Trafność %", "Okno ≤10 %"], ascending=False)
        .reset_index(drop=True)
    )

    eval_break_before = [""] * n_eval
    for i in range(1, n_eval):
        if eval_session_ids[i] != eval_session_ids[i - 1]:
            prev_raw = int(eval_target_indices[i - 1])
            curr_raw = int(eval_target_indices[i])
            between_reasons = break_reasons[prev_raw:curr_raw]
            eval_break_before[i] = "night" if "night" in between_reasons else "gap"

    eval_meta = {
        "target_ids": eval_target_ids,
        "target_times": [draw_times_tuple[i] for i in eval_target_indices],
        "target_sets": [set(numbers_lists[i]) for i in eval_target_indices],
        "session_ids": eval_session_ids,
        "break_before": eval_break_before,
        "excluded_nights": excluded_nights,
        "excluded_gaps": excluded_gaps,
        "latest_session_id": latest_session_id,
        "valid_trans_all": valid_trans,
        "ewma_R_last": ewma_R[-1],
    }

    return df_summary, details_store, eval_meta, n_eval


# =====================================================================
# 5. INTERFEJS APLIKACJI (MOBILE-FIRST, ZERO SELECTBOX -> ZERO KLAWIATURY)
# =====================================================================
col_head_l, col_head_r = st.columns([3.2, 1.2])
with col_head_l:
    st.markdown("### 🎯 Keno Panel AI v2")
with col_head_r:
    if st.button("🔄 Odśwież", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

with st.spinner("Pobieram historię do 1450 losowań z wynikikeno.pl..."):
    df, status_msg = fetch_keno_full_history(target_draws=1450)

if df.empty or len(df) < 30:
    st.error(status_msg)
    st.stop()

last_draw = df.iloc[-1]

# Kompaktowe przełączniki radiowe (nigdy nie wysuwają klawiatury ekranowej na telefonie!)
c_set1, c_set2 = st.columns([1.15, 1.0])
with c_set1:
    k_pick = st.radio(
        "Liczb na typie:",
        options=[2, 3, 4],
        index=1,
        horizontal=True,
        format_func=lambda x: f"{x}",
    )
with c_set2:
    hold_n = st.radio(
        "Tryb gry serią:",
        options=[1, 5, 10],
        index=0,
        horizontal=True,
        format_func=lambda x: "Co los." if x == 1 else f"Seria {x}",
    )

eval_depth = st.radio(
    "Zakres autotestu:",
    options=[1200, 600, 300],
    index=0,
    horizontal=True,
    format_func=lambda x: f"{x} los.",
)

numbers_tuple = tuple(tuple(x) for x in df["numbers_list"].tolist())
draw_ids_tuple = tuple(df["draw_id"].tolist())
draw_times_tuple = tuple(df["draw_time"].tolist())

with st.spinner("Autotest 6 systemów (sesje dzienne, P90, zgodność modeli)..."):
    df_rank, details_store, eval_meta, actual_eval_n = run_full_backtest(
        numbers_tuple=numbers_tuple,
        draw_ids_tuple=draw_ids_tuple,
        draw_times_tuple=draw_times_tuple,
        k_pick=k_pick,
        target_eval_draws=eval_depth,
        max_wait=10,
        hold_n=hold_n,
    )

st.caption(
    f"{status_msg} • Ostatnie: **#{last_draw['draw_id']}** ({last_draw['draw_time']}) • "
    f"Wykluczono: **{eval_meta['excluded_nights']}** nocy, **{eval_meta['excluded_gaps']}** luk"
)

baseline = theoretical_keno_baseline(k_pick=k_pick, max_wait=10)

best_row = df_rank.iloc[0]
best_sys = str(best_row["System"])
best_win = int(best_row["Zakres (W)"])

# Mobilny wybór strategii BEZ rozwijanej listy wysuwającej klawiaturę
active_sys, active_win = best_sys, best_win
with st.expander(f"⚙️ Algorytm: Auto ➔ {best_sys} (okno {best_win}) — stuknij, aby zmienić ręcznie", expanded=False):
    override_mode = st.radio(
        "Wybór trybu:",
        options=["🤖 Auto (Lider P90)", "🎛️ Wybór ręczny"],
        index=0,
        horizontal=True,
    )
    if override_mode == "🎛️ Wybór ręczny":
        avail_wins = sorted(df_rank["Zakres (W)"].unique().tolist())
        active_sys = st.radio(
            "System:",
            options=list(STRATEGY_DESCRIPTIONS.keys()),
            index=list(STRATEGY_DESCRIPTIONS.keys()).index(best_sys),
            horizontal=False,
        )
        active_win = st.radio(
            "Okno analizy (W):",
            options=avail_wins,
            index=avail_wins.index(best_win) if best_win in avail_wins else 0,
            horizontal=True,
        )

active_data = details_store[(active_sys, active_win)]
active_metrics = active_data["metrics"]
next_pick = active_data["next_pick"]
live_votes = active_data["live_votes"]
live_signal = active_data["live_signal"]
series_state = active_data["series_state"]

tab_live, tab_map100, tab_rank, tab_classic = st.tabs(
    ["🎯 Typ LIVE", "🗺️ Mapa 100", "🤖 Ranking", "📋 Tabela T+1"]
)

# =====================================================================
# ZAKŁADKA 1: TYP NA NASTĘPNE LOSOWANIE + SYGNAŁ + ROZPIS PAR
# =====================================================================
with tab_live:
    if live_signal:
        st.markdown(
            f"""
            <div class="signal-bar signal-go">
                <span>🟢 SYGNAŁ: WEJŚCIE (Zgodność modeli)</span>
                <span style="font-size:12px; opacity:0.92;">
                    Trafność na sygnałach: {active_metrics['signal_doublet_pct']:.1f}% ({active_metrics['signal_draws']} los.)
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="signal-bar signal-wait">
                <span>🟡 SYGNAŁ: CZEKAJ (Rozbieżne modele)</span>
                <span style="font-size:12px; opacity:0.92;">
                    Trafność na sygnałach: {active_metrics['signal_doublet_pct']:.1f}% ({active_metrics['signal_pct_draws']:.0f}% los.)
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    balls_html_parts = []
    for ball_val, v_cnt in zip(next_pick, live_votes):
        v_cls = "strong" if v_cnt >= 2 else ""
        balls_html_parts.append(
            f"<div class='keno-ball-box'>"
            f"<div class='keno-ball'>{ball_val:02d}</div>"
            f"<span class='keno-ball-vote {v_cls}'>{v_cnt}/5 mod.</span>"
            f"</div>"
        )
    balls_html = "".join(balls_html_parts)

    streak_now = active_metrics["current_dry_streak"]
    last_min = _parse_hhmm(str(last_draw["draw_time"]))
    is_end_of_day = (last_min is not None) and (last_min >= 23 * 60 + 50)

    if active_metrics["is_fresh_day"]:
        streak_badge_cls, streak_label = "badge-blue", "☀️ Nowa sesja dzienna"
    elif streak_now == 0:
        streak_badge_cls, streak_label = "badge-green", "Ostatnio: TRAFIONY DUBLET!"
    elif streak_now <= 5:
        streak_badge_cls, streak_label = "badge-green", f"Przerwa dziś: {streak_now} los."
    elif streak_now <= 9:
        streak_badge_cls, streak_label = "badge-amber", f"Przerwa dziś: {streak_now} los."
    else:
        streak_badge_cls, streak_label = "badge-red", f"Przerwa dziś: {streak_now} los."

    series_badge_html = ""
    if hold_n > 1:
        if series_state["locked"]:
            series_badge_html = (
                f"<span class='badge-pill badge-purple'>"
                f"🔒 Seria {series_state['step']}/{hold_n} (z #{series_state['locked_from_id']})</span>"
            )
        else:
            series_badge_html = f"<span class='badge-pill badge-purple'>🆕 Nowa seria 1/{hold_n}</span>"

    night_note_html = (
        "<div style='margin-top:8px; padding:6px 10px; border-radius:8px; background:#312e81; "
        "color:#e0e7ff; font-size:12px; text-align:center;'>"
        "🌙 Koniec losowań na dziś (23:54). Kolejne o 06:34 — przejście nocne wykluczone ze statystyk.</div>"
        if is_end_of_day
        else ""
    )

    st.markdown(
        f"""
        <div class="keno-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                <span style="color:#cbd5e1; font-size:13px; font-weight:700;">
                    TYP NA KOLEJNE LOSOWANIE (po #{last_draw['draw_id']})
                </span>
                <span class="badge-pill {streak_badge_cls}">{streak_label}</span>
            </div>
            <div class="keno-balls-wrap">{balls_html}</div>
            <div style="text-align:center; margin-top:6px;">
                <span class="badge-pill badge-blue">{active_sys}</span>
                <span class="badge-pill badge-green">Okno: {active_win} los.</span>
                {series_badge_html}
            </div>
            <div style="color:#cbd5e1; font-size:12px; text-align:center; margin-top:6px;">
                {STRATEGY_DESCRIPTIONS[active_sys]}
            </div>
            {night_note_html}
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Rozpis na kupony 2-liczbowe (Dublety 2/2) dla trybu 3 lub 4 liczb
    if k_pick >= 3:
        pairs_list = list(combinations(next_pick, 2))
        pair_chips = "".join(
            f"<div class='pair-chip'><span>P{idx_p + 1}</span>{a:02d} – {b:02d}</div>"
            for idx_p, (a, b) in enumerate(pairs_list)
        )
        n_pairs = len(pairs_list)
        coupons_per_100 = active_metrics["pair_coupons_won"] / max(actual_eval_n, 1) * 100.0
        st.markdown(
            f"""
            <div class="keno-card">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                    <span style="font-size:13px; color:#f1f5f9; font-weight:800;">
                        📦 Rozpis {k_pick} liczb na {n_pairs} kupony po 2 liczby (Dublety 2/2)
                    </span>
                    <span class="badge-pill badge-blue">
                        Wygrane kupony 2/2: {active_metrics['pair_coupons_won']} ({coupons_per_100:.1f} / 100 los.)
                    </span>
                </div>
                <div class="pairs-wrap">{pair_chips}</div>
                <div style="font-size:11.5px; color:#94a3b8; text-align:center; margin-top:8px;">
                    Trafienie 2 z {k_pick} liczb daje <b>1 wygrany dublet 2/2</b>, a trafienie 3 liczb daje <b>3 wygrane dublety 2/2 naraz</b>.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    m1, m2 = st.columns(2)
    diff_dbl = active_metrics["doublet_pct"] - baseline["p_doublet_pct"]
    m1.metric(
        f"Trafność dubletu ({actual_eval_n} los.)",
        f"{active_metrics['doublet_pct']:.1f}%",
        f"{diff_dbl:+.1f} pp vs baza ({baseline['p_doublet_pct']:.1f}%)",
    )
    diff_w10 = active_metrics["win10_pct"] - baseline["p_doublet_in_10_pct"]
    m2.metric(
        "Dublet w oknie ≤10 (dzienne)",
        f"{active_metrics['win10_pct']:.1f}%",
        f"{diff_w10:+.1f} pp vs baza ({baseline['p_doublet_in_10_pct']:.1f}%)",
    )

    m3, m4 = st.columns(2)
    m3.metric(
        "90% przerw ≤ / Maks. przerwa",
        f"{active_metrics['p90_dry']:.0f} / {active_metrics['max_dry_streak']} los.",
        f"Śr. odstęp: {active_metrics['avg_gap']:.1f} los.",
    )
    m4.metric(
        "Forma z ostatnich 300 los.",
        f"{active_metrics['recent300_pct']:.1f}%",
        f"Trójki (3/3): {active_metrics['triple_count']}" if k_pick >= 3 else f"Min. 1 traf.: {active_metrics['ge1_pct']:.1f}%",
    )

    if actual_eval_n > 0:
        last_eval_pred = active_data["preds_eval"][-1].tolist()
        last_eval_hits = int(active_data["hits"][-1])
        last_eval_id = eval_meta["target_ids"][-1]
        last_eval_time = eval_meta["target_times"][-1]
        last_eval_set = eval_meta["target_sets"][-1]
        mini_balls = "".join(
            f"<span class='keno-mini-ball {'hit' if n in last_eval_pred else ''}'>{n:02d}</span>"
            for n in sorted(last_eval_set)
        )
        st.markdown(
            f"""
            <div class="keno-card">
                <div style="font-size:13px; color:#f1f5f9; font-weight:700;">
                    Ostatnie rozliczone losowanie #{last_eval_id} ({last_eval_time})
                </div>
                <div style="font-size:12px; color:#cbd5e1; margin-top:2px;">
                    Typ algorytmu: <b>{', '.join(f'{x:02d}' for x in last_eval_pred)}</b>
                    ➔ Trafiono: <b>{last_eval_hits}/{k_pick}</b>
                </div>
                <div class="keno-mini-balls">{mini_balls}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with st.expander("ℹ️ Co oznaczają nowe wskaźniki (P90, Sygnał, Seria)"):
        st.markdown(
            f"""
            - **Sygnał WEJŚCIA (`🟢`):** Pojawia się przy silnym konsensusie 5 niezależnych modeli bazowych (dla 2 liczb: obie w TOP-5 ≥2 modeli lub 1 w ≥3; dla 3 liczb: suma głosów ≥6 i min. 2 liczby z ≥2 głosami; dla 4 liczb: suma ≥9 i min. 3 liczby z ≥2 głosami). System kontrariański `Opóźnione (Cold Gap)` z natury rzadko zgadza się z modelami gorącymi. Licznik `X/5 mod.` pod każdą kulką pokazuje, ile modeli ją wspiera.
            - **90% przerw ≤ (P90):** Zamiast karać świetną strategię za jedną przypadkową czarną serię z 1200 losowań, ranking ocenia 90. percentyl długości przerw — czyli granicę, której strategia nie przekracza w 9 na 10 serii.
            - **Tryb serii (`Seria 5` / `Seria 10`):** Zamiast zmieniać liczby co 4 minuty, blokuje wybrany układ aż do trafienia dubletu (maks. 5 lub 10 losowań, z resetem o północy).
            - **Matematyczna baza ({k_pick} liczb):** Dublet w 1 losowaniu `{baseline['p_doublet_pct']:.2f}%` | min. 1 dublet w 10 losowaniach `{baseline['p_doublet_in_10_pct']:.1f}%`.
            """
        )


# =====================================================================
# ZAKŁADKA 2: MAPA TRAFIEŃ Z OSTATNICH 100 LOSOWAŃ
# =====================================================================
with tab_map100:
    st.markdown("#### 🗺️ Mapa trafień — ostatnie 100 losowań")
    hold_label = "Co losowanie" if hold_n == 1 else f"Blokada {hold_n} los."
    st.caption(f"Model: **{active_sys}** (okno **{active_win}**) • **{k_pick} liczb** • **{hold_label}**")

    only_sig_map = st.checkbox("🟢 Wyróżnij tylko losowania z sygnałem WEJŚCIA (przygaś resztę)", value=False)

    map_n = min(100, len(active_data["hits"]))
    hits_100 = active_data["hits"][-map_n:]
    preds_100 = active_data["preds_eval"][-map_n:]
    ids_100 = eval_meta["target_ids"][-map_n:]
    times_100 = eval_meta["target_times"][-map_n:]
    sets_100 = eval_meta["target_sets"][-map_n:]
    sess_100 = eval_meta["session_ids"][-map_n:]
    breaks_100 = eval_meta["break_before"][-map_n:]
    sigs_100 = active_data["signal_mask"][-map_n:]

    metrics_100 = _compute_metrics(
        hits_arr=hits_100,
        session_ids_arr=sess_100,
        k_pick=k_pick,
        max_wait=10,
        latest_session_id=eval_meta["latest_session_id"],
    )
    sig100_cnt = int(sigs_100.sum())
    sig100_dbl = int((hits_100[sigs_100] >= 2).sum()) if sig100_cnt > 0 else 0
    sig100_pct = (sig100_dbl / sig100_cnt * 100.0) if sig100_cnt > 0 else 0.0

    s1, s2 = st.columns(2)
    s1.metric("Dublety w 100 los.", f"{metrics_100['doublet_count']} ({metrics_100['doublet_pct']:.0f}%)")
    s2.metric("Okna ≤10 (dzienne)", f"{metrics_100['win10_pct']:.1f}%")

    s3, s4 = st.columns(2)
    s3.metric("P90 / Maks. przerwa", f"{metrics_100['p90_dry']:.0f} / {metrics_100['max_dry_streak']} los.")
    s4.metric("Sygnał WEJŚCIA (100)", f"{sig100_dbl}/{sig100_cnt} ({sig100_pct:.0f}%)")

    st.markdown(
        """
        <div style="display:flex; flex-wrap:wrap; justify-content:center; gap:6px; margin:8px 0 4px 0;">
            <span class="badge-pill badge-green">3+ trafień</span>
            <span class="badge-pill badge-blue">2 (Dublet)</span>
            <span class="badge-pill badge-amber">1 trafienie</span>
            <span class="badge-pill badge-gray">0 (Pudło)</span>
        </div>
        <div style="font-size:11.5px; text-align:center; opacity:0.8; margin-bottom:6px;">
            Zielona kropka w rogu kafelka = sygnał WEJŚCIA. Kafelki od najnowszego (lewy górny róg).
        </div>
        """,
        unsafe_allow_html=True,
    )

    session_blocks = []
    if map_n > 0:
        curr_block = [map_n - 1]
        for idx in range(map_n - 2, -1, -1):
            if sess_100[idx] == sess_100[idx + 1]:
                curr_block.append(idx)
            else:
                session_blocks.append((curr_block, breaks_100[idx + 1]))
                curr_block = [idx]
        session_blocks.append((curr_block, ""))

    global_order = 1
    map_html_parts = []
    for blk_idx, (indices_desc, break_after_block) in enumerate(session_blocks):
        newest_i = indices_desc[0]
        oldest_i = indices_desc[-1]
        blk_hits = hits_100[indices_desc]
        blk_dbl = int((blk_hits >= 2).sum())
        blk_len = len(indices_desc)
        blk_label = "☀️ Bieżąca sesja" if blk_idx == 0 else f"📅 Wcześniejsza sesja (-{blk_idx})"

        map_html_parts.append(
            f"<div class='session-header'>"
            f"<span>{blk_label} ({times_100[oldest_i]} – {times_100[newest_i]})</span>"
            f"<span>{blk_len} los. • Dublety: {blk_dbl}</span>"
            f"</div>"
        )

        cells_html = []
        for i in indices_desc:
            h = int(hits_100[i])
            d_id = ids_100[i]
            d_tm = times_100[i]
            is_sig = bool(sigs_100[i])
            p_nums = ", ".join(f"{x:02d}" for x in preds_100[i])
            matched = sorted([int(x) for x in preds_100[i] if int(x) in sets_100[i]])
            matched_str = ", ".join(f"{x:02d}" for x in matched) if matched else "brak"

            cls = "hm-3" if h >= 3 else f"hm-{h}"
            if is_sig:
                cls += " sig-dot"
            if only_sig_map and not is_sig:
                cls += " dimmed"

            sig_txt = "WEJŚCIE" if is_sig else "CZEKAJ"
            tooltip = f"#{d_id} ({d_tm}) | {sig_txt} | Typ: [{p_nums}] | Trafione: {h} ({matched_str})"
            cells_html.append(
                f"<div class='hitmap-cell {cls}' title='{tooltip}'>"
                f"<span class='hm-val'>{h}</span>"
                f"<span class='hm-sub hm-time'>{d_tm}</span>"
                f"<span class='hm-sub hm-idx'>#{global_order}</span>"
                f"</div>"
            )
            global_order += 1

        map_html_parts.append(f"<div class='hitmap-grid'>{''.join(cells_html)}</div>")

        if break_after_block == "night":
            map_html_parts.append(
                "<div class='night-divider'>🌙 Przerwa nocna (23:54 ➔ 06:34) — granica dnia</div>"
            )
        elif break_after_block == "gap":
            map_html_parts.append(
                "<div class='gap-divider'>⚠️ Luka w archiwum losowań — sesje rozdzielone</div>"
            )

    st.markdown("".join(map_html_parts), unsafe_allow_html=True)

    st.markdown("##### 📋 Historia ostatnich 100 losowań (szczegóły)")
    hist_rows = []
    for rev_i in range(map_n - 1, -1, -1):
        h = int(hits_100[rev_i])
        is_sig = bool(sigs_100[rev_i])
        if only_sig_map and not is_sig:
            continue
        pred_list = [int(x) for x in preds_100[rev_i]]
        matched = [x for x in pred_list if x in sets_100[rev_i]]
        status_icon = "🟩 3+" if h >= 3 else ("🟦 Dublet" if h == 2 else ("🟨 1" if h == 1 else "⬜ 0"))
        hist_rows.append(
            {
                "Losowanie": f"#{ids_100[rev_i]}",
                "Czas": times_100[rev_i],
                "Sygnał": "🟢" if is_sig else "🟡",
                "Typ": " ".join(f"{x:02d}" for x in pred_list),
                "Trafione": " ".join(f"{x:02d}" for x in matched) if matched else "—",
                "Wynik": status_icon,
            }
        )
    st.dataframe(
        pd.DataFrame(hist_rows),
        hide_index=True,
        use_container_width=True,
        height=380,
    )


# =====================================================================
# ZAKŁADKA 3: RANKING 6 SYSTEMÓW I ZAKRESÓW (NAPRAWIONY INDEKS P90)
# =====================================================================
with tab_rank:
    st.markdown(f"#### 🤖 Ranking P90: 6 systemów × {len(WINDOWS_TO_TEST)} zakresów ({actual_eval_n} los.)")
    st.caption(
        f"Baza losowa ({k_pick} liczb): dublet **{baseline['p_doublet_pct']:.2f}%** | "
        f"okno 10 los.: **{baseline['p_doublet_in_10_pct']:.1f}%** • "
        f"Tryb: **{'Co los.' if hold_n == 1 else f'Seria {hold_n}'}**"
    )

    st.markdown("##### 🏆 Najlepszy zakres (W) dla każdego systemu")
    best_per_sys = (
        df_rank.sort_values(by="Indeks Jakości", ascending=False)
        .groupby("System", as_index=False)
        .first()
        .sort_values(by="Indeks Jakości", ascending=False)
    )
    compact_cols = [
        "System",
        "Zakres (W)",
        "Trafność %",
        "Ost. 300 %",
        "Okno ≤10 %",
        "P90 przerwy",
        "Indeks Jakości",
    ]
    st.dataframe(
        best_per_sys[compact_cols],
        hide_index=True,
        use_container_width=True,
    )

    st.markdown("##### 📊 Porównanie: cała próba vs ostatnie 300 losowań (%)")
    chart_df = best_per_sys.set_index("System")[["Trafność %", "Ost. 300 %", "Sygnał WEJ. %"]]
    st.bar_chart(chart_df, height=250)

    with st.expander("📂 Pełny ranking wszystkich 36 kombinacji (System × Zakres)"):
        st.dataframe(
            df_rank,
            hide_index=True,
            use_container_width=True,
            height=420,
        )


# =====================================================================
# ZAKŁADKA 4: KLASYCZNA TABELA POZYCJI T+1 (Z ROZSTRZYGANIEM REMISÓW)
# =====================================================================
with tab_classic:
    st.markdown("#### 📋 Analiza pozycji T+1 (z rozstrzyganiem remisów)")
    classic_win = st.radio(
        "Zakres analizy pozycji:",
        options=[15, 20, 30, 50, 100],
        index=1,
        horizontal=True,
    )
    win_len = min(classic_win, len(df))
    df_win = df.tail(win_len).copy().reset_index(drop=True)
    valid_win = eval_meta["valid_trans_all"][-(win_len - 1) :] if win_len > 1 else np.array([], dtype=bool)
    sets_list = df_win["numbers_set"].tolist()
    valid_trans_cnt = int(valid_win.sum())
    ewma_r_last = eval_meta["ewma_R_last"]

    pos_rows = []
    for i in range(1, 21):
        col_name = f"pos_{i}"
        vals = df_win[col_name].tolist()
        hit_positions = [k for k in range(len(valid_win)) if valid_win[k] and (vals[k] in sets_list[k + 1])]
        rep_cnt = len(hit_positions)
        rep_pct = (rep_cnt / valid_trans_cnt * 100.0) if valid_trans_cnt > 0 else 0.0
        draws_since_hit = (len(valid_win) - 1 - hit_positions[-1]) if hit_positions else win_len
        pos_rows.append(
            {
                "Pozycja": f"Poz. {i:02d}",
                "Trafienia T+1": rep_cnt,
                "Skut. %": round(rep_pct, 1),
                "Świeżość": round(float(ewma_r_last[i - 1]), 2),
                "Ost. traf.": f"{draws_since_hit} los. temu" if hit_positions else "brak",
                "Liczba teraz": int(last_draw[col_name]),
                "_sort": rep_cnt + 0.05 * float(ewma_r_last[i - 1]),
            }
        )
    df_pos_classic = (
        pd.DataFrame(pos_rows)
        .sort_values(by="_sort", ascending=False, kind="mergesort")
        .drop(columns=["_sort"])
        .reset_index(drop=True)
    )
    st.caption(
        f"Uwzględniono {valid_trans_cnt} ciągłych przejść dziennych. "
        f"Przy remisie liczby trafień wygrywa pozycja z wyższą **Świeżością**."
    )
    st.dataframe(
        df_pos_classic,
        hide_index=True,
        use_container_width=True,
        height=440,
    )

    with st.expander("🔍 Podgląd ostatnich 15 losowań (kolorowane powtórzenia)"):
        df_sub = df.tail(15).copy().reset_index(drop=True)
        valid_sub = eval_meta["valid_trans_all"][-(len(df_sub) - 1) :] if len(df_sub) > 1 else np.array([], dtype=bool)
        rows_html = []
        for idx in range(len(df_sub) - 1, -1, -1):
            r = df_sub.iloc[idx]
            nxt = (
                df_sub.iloc[idx + 1]["numbers_set"]
                if (idx + 1 < len(df_sub) and valid_sub[idx])
                else set()
            )
            prv = (
                df_sub.iloc[idx - 1]["numbers_set"]
                if (idx - 1 >= 0 and valid_sub[idx - 1])
                else set()
            )
            cells = []
            for n in r["numbers_list"]:
                is_src = n in nxt
                is_hit = n in prv
                if is_src and is_hit:
                    style = "border:2px solid #fff; background:rgba(255,51,51,0.35); color:#fff; border-radius:50%;"
                elif is_src:
                    style = "border:1.5px solid #fff; color:#fff; border-radius:4px;"
                elif is_hit:
                    style = "border:1.5px solid #ff4d4d; background:rgba(255,51,51,0.22); color:#ff7878; border-radius:50%;"
                else:
                    style = "color:#8d97ab;"
                cells.append(
                    f"<td style='padding:3px 2px; text-align:center;'>"
                    f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                    f"width:22px; height:22px; font-size:10px; font-weight:700; {style}'>{n:02d}</span></td>"
                )
            rows_html.append(
                f"<tr style='border-bottom:1px solid #242a38;'>"
                f"<td style='padding:4px 5px; font-size:10px; color:#fff; font-weight:700; white-space:nowrap;'>#{r['draw_id']}</td>"
                f"{''.join(cells)}</tr>"
            )
            if idx > 0 and not valid_sub[idx - 1]:
                rows_html.append(
                    "<tr><td colspan='21' style='text-align:center; font-size:10px; color:#c7d2fe; "
                    "background:#1e1b4b; padding:3px;'>🌙 Przerwa nocna / luka</td></tr>"
                )
        html_tbl = f"""
        <div style='overflow-x:auto; background:#0e1117; border:1px solid #2b3345; border-radius:10px; padding:4px; font-family:sans-serif;'>
            <table style='width:100%; border-collapse:collapse;'>
                <tbody>{''.join(rows_html)}</tbody>
            </table>
        </div>
        """
        components.html(html_tbl, height=430, scrolling=True)
