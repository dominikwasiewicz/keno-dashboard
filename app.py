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
    hits_arr
