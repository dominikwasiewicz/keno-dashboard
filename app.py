import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import requests
from bs4 import BeautifulSoup
import re
import datetime

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

st.set_page_config(page_title="Panel Analityczny Keno v2 — Algorytm Zakresów 2–20", layout="wide")


# =====================================================================
# CZAS I PRZERWA NOCNA (23:54 – 06:30)
# =====================================================================
NIGHT_START_MIN = 23 * 60 + 54   # 23:54 — ostatnie losowanie dnia
MORNING_START_MIN = 6 * 60 + 30  # 06:30 — koniec przerwy nocnej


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
    return clock_in_break or last_was_closing, now_pl.strftime("%H:%M")


def compute_valid_transitions(df_in):
    """
    Oznacza ważne, ciągłe przejścia t -> t+1.
    Wyklucza przerwę nocną po 23:54 aż do 06:30 oraz przeskoki numeracji / luki > 15 min.
    """
    n = len(df_in)
    valid = np.zeros(max(0, n - 1), dtype=bool)
    times = [parse_time_to_minutes(t) for t in df_in["draw_time"].tolist()]
    ids = pd.to_numeric(df_in["draw_id"], errors="coerce").to_numpy()

    for t in range(n - 1):
        mt = times[t]
        mn = times[t + 1]
        if mt is None or mn is None:
            continue
        if not np.isnan(ids[t]) and not np.isnan(ids[t + 1]):
            if int(ids[t + 1] - ids[t]) != 1:
                continue
        if mt >= NIGHT_START_MIN:
            continue
        if mt < MORNING_START_MIN or mn < MORNING_START_MIN:
            continue
        diff = mn - mt
        if 1 <= diff <= 15 and mn <= NIGHT_START_MIN:
            valid[t] = True

    return valid


# =====================================================================
# POBIERANIE HISTORII (1500+ LOSOWAŃ)
# =====================================================================
@st.cache_data(ttl=60)
def fetch_keno_full_history(target_draws=1650):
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
    for days_back in range(0, 9):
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
        return df_out, f"🟢 Załadowano {len(df_out)} autentycznych losowań Keno"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych."


# =====================================================================
# OBLICZANIE ODSTĘPÓW I METRYK
# =====================================================================
def compute_gap_stats(hit_bools):
    n = len(hit_bools)
    if n == 0:
        return {"current_gap": 0, "avg_gap": 0.0, "median_gap": 0.0, "max_gap": 0, "current_streak": 0}

    hit_indices = np.where(hit_bools)[0]
    if len(hit_indices) == 0:
        return {"current_gap": n, "avg_gap": float(n), "median_gap": float(n), "max_gap": n, "current_streak": 0}

    current_gap = int((n - 1) - hit_indices[-1])
    inter_gaps = (np.diff(hit_indices) - 1) if len(hit_indices) >= 2 else np.array([], dtype=int)

    all_dry = list(inter_gaps) + [int(hit_indices[0]), current_gap]
    max_gap = int(max(all_dry)) if all_dry else 0
    avg_gap = float(np.mean(inter_gaps)) if len(inter_gaps) > 0 else float(current_gap)
    median_gap = float(np.median(inter_gaps)) if len(inter_gaps) > 0 else float(current_gap)

    streak = 0
    for val in reversed(hit_bools):
        if val:
            streak += 1
        else:
            break

    return {
        "current_gap": current_gap,
        "avg_gap": round(avg_gap, 2),
        "median_gap": round(median_gap, 1),
        "max_gap": max_gap,
        "current_streak": streak,
    }


def summarize_hits_array(hits_arr):
    n = len(hits_arr)
    if n == 0:
        return {}
    hit_2 = (hits_arr == 2)
    hit_ge1 = (hits_arr >= 1)
    pct_2 = float(hit_2.mean() * 100.0)
    pct_ge1 = float(hit_ge1.mean() * 100.0)
    pct_single = float(hits_arr.sum() / (2.0 * n) * 100.0)
    score = (0.60 * (pct_2 / 7.8675) + 0.40 * (pct_single / 28.5714)) * 100.0
    g2 = compute_gap_stats(hit_2)
    g1 = compute_gap_stats(hit_ge1)
    return {
        "N": n,
        "Traf_2z2": int(hit_2.sum()),
        "Pct_2z2": round(pct_2, 2),
        "Traf_min1z2": int(hit_ge1.sum()),
        "Pct_min1z2": round(pct_ge1, 2),
        "Skut_liczb_pct": round(pct_single, 2),
        "Score": round(score, 2),
        "Akt_odstep_2z2": g2["current_gap"],
        "Sr_odstep_2z2": g2["avg_gap"],
        "Med_odstep_2z2": g2["median_gap"],
        "Max_odstep_2z2": g2["max_gap"],
        "Akt_odstep_1z2": g1["current_gap"],
        "Sr_odstep_1z2": g1["avg_gap"],
        "Max_odstep_1z2": g1["max_gap"],
        "Seria_min1z2": g1["current_streak"],
    }


# =====================================================================
# SILNIK V2: ZAKRESY 2–20 + WALK-FORWARD + HYBRYDA POZYCJA/LICZBA
# =====================================================================
@st.cache_data(ttl=60)
def run_v2_algorithm(df_input, history_limit=1500, min_w=2, max_w=20, recent_window=150):
    n = len(df_input)
    valid_trans = compute_valid_transitions(df_input)
    excluded_count = int((~valid_trans).sum())

    nums_mat = np.array(df_input["numbers_list"].tolist(), dtype=np.int32)
    sets_list = df_input["numbers_set"].tolist()
    draw_ids = df_input["draw_id"].tolist()
    draw_times = df_input["draw_time"].tolist()

    valid_k = np.where(valid_trans)[0]
    nv = len(valid_k)
    if nv < max_w + 10:
        return None

    # Macierze trafień na ważnych przejściach (wykluczając przerwy nocne 23:54–06:30)
    H_pos = np.zeros((nv, 20), dtype=np.int32)
    App_num = np.zeros((nv, 70), dtype=np.int32)
    Rep_num = np.zeros((nv, 70), dtype=np.int32)

    for v_i, k in enumerate(valid_k):
        row_nums = nums_mat[k]
        nxt_set = sets_list[k + 1]
        for p in range(20):
            ball = row_nums[p]
            App_num[v_i, ball - 1] = 1
            if ball in nxt_set:
                H_pos[v_i, p] = 1
                Rep_num[v_i, ball - 1] = 1

    P_pos = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(H_pos, axis=0)])
    P_app = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(App_num, axis=0)])
    P_rep = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(Rep_num, axis=0)])
    V_pref = np.concatenate([[0], np.cumsum(valid_trans.astype(np.int32))])

    eligible_t = [int(k) for k in valid_k if V_pref[k] >= (max_w - 1)]
    eval_indices = eligible_t[-history_limit:]
    num_eval = len(eval_indices)
    if num_eval < 50:
        return None

    pos_indices = np.arange(20)
    num_w = max_w - min_w + 1
    hits_by_w = np.zeros((num_w, num_eval), dtype=np.int32)
    picks_by_w = np.zeros((num_w, num_eval, 2), dtype=np.int32)

    range_rows = []
    details_by_range = {}
    now_picks_by_w = {}

    t_last = n - 1
    v_pos_last = int(V_pref[t_last])

    # 1. Ocena wszystkich zakresów W = 2..20
    for w_idx, W in enumerate(range(min_w, max_w + 1)):
        win_steps = W - 1
        picks_log = []

        for idx_i, t in enumerate(eval_indices):
            v_pos = int(V_pref[t])
            win_hits = P_pos[v_pos] - P_pos[v_pos - win_steps]
            lt_start = max(0, v_pos - history_limit)
            lt_hits = P_pos[v_pos] - P_pos[lt_start]

            order = np.lexsort((pos_indices, -lt_hits, -win_hits))
            p1, p2 = int(order[0]), int(order[1])
            b1, b2 = int(nums_mat[t, p1]), int(nums_mat[t, p2])

            picks_by_w[w_idx, idx_i, 0] = b1
            picks_by_w[w_idx, idx_i, 1] = b2

            nxt_set = sets_list[t + 1]
            c = (1 if b1 in nxt_set else 0) + (1 if b2 in nxt_set else 0)
            hits_by_w[w_idx, idx_i] = c

            if idx_i >= num_eval - 40:
                picks_log.append({
                    "Nr źródłowy": draw_ids[t],
                    "Czas": draw_times[t],
                    "Cel (T+1)": draw_ids[t + 1],
                    "Pozycje": f"P{p1+1:02d}, P{p2+1:02d}",
                    "Wybrane 2": f"{b1:02d}, {b2:02d}",
                    "Wynik": f"{c}/2",
                })

        full_stats = summarize_hits_array(hits_by_w[w_idx])
        rec_stats = summarize_hits_array(hits_by_w[w_idx, -min(recent_window, num_eval):])

        # Stabilny wynik łączący 1500 losowań (60%) i świeżą formę 150 losowań (40%)
        adapt_score = round(0.60 * full_stats["Score"] + 0.40 * rec_stats["Score"], 2)

        # Typ dla zakresu W na KOLEJNE losowanie
        win_hits_now = P_pos[v_pos_last] - P_pos[v_pos_last - win_steps]
        lt_hits_now = P_pos[v_pos_last] - P_pos[max(0, v_pos_last - history_limit)]
        order_now = np.lexsort((pos_indices, -lt_hits_now, -win_hits_now))
        p1_n, p2_n = int(order_now[0]), int(order_now[1])
        b1_n, b2_n = int(nums_mat[t_last, p1_n]), int(nums_mat[t_last, p2_n])
        now_picks_by_w[w_idx] = (b1_n, b2_n, p1_n + 1, p2_n + 1)

        range_rows.append({
            "Zakres": W,
            "Score_1500": full_stats["Score"],
            "Score_150": rec_stats["Score"],
            "Score_Adapt": adapt_score,
            "Traf_2z2": full_stats["Traf_2z2"],
            "Pct_2z2": full_stats["Pct_2z2"],
            "Pct_2z2_150": rec_stats["Pct_2z2"],
            "Traf_min1z2": full_stats["Traf_min1z2"],
            "Pct_min1z2": full_stats["Pct_min1z2"],
            "Skut_liczb_pct": full_stats["Skut_liczb_pct"],
            "Akt_odstep_2z2": full_stats["Akt_odstep_2z2"],
            "Sr_odstep_2z2": full_stats["Sr_odstep_2z2"],
            "Med_odstep_2z2": full_stats["Med_odstep_2z2"],
            "Max_odstep_2z2": full_stats["Max_odstep_2z2"],
            "Akt_odstep_1z2": full_stats["Akt_odstep_1z2"],
            "Sr_odstep_1z2": full_stats["Sr_odstep_1z2"],
            "Max_odstep_1z2": full_stats["Max_odstep_1z2"],
            "Seria_min1z2": full_stats["Seria_min1z2"],
            "Poz_1": p1_n + 1,
            "Poz_2": p2_n + 1,
            "Liczba_1": b1_n,
            "Liczba_2": b2_n,
        })
        details_by_range[W] = {"picks_log": picks_log}

    # 2. UCZCIWY TEST KROCZĄCY (WALK-FORWARD OUT-OF-SAMPLE) DLA 4 STRATEGII
    warmup = min(300, num_eval // 3)
    wf_len = num_eval - warmup

    w_hit2_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum((hits_by_w == 2).astype(np.int32), axis=1)])
    w_balls_pref = np.hstack([np.zeros((num_w, 1), dtype=np.int32), np.cumsum(hits_by_w, axis=1)])

    strat_keys = [
        "A_single_best",
        "B_top5_consensus",
        "C_adaptive_top5",
        "D_hybrid_pos_num",
    ]
    strat_names = {
        "A_single_best": "A: Pojedynczy lider (v1)",
        "B_top5_consensus": "B: Konsensus TOP 5 zakresów",
        "C_adaptive_top5": "C: Adaptacyjna (1500 + forma 150)",
        "D_hybrid_pos_num": "D: Hybryda (Zakresy + Powtarzalność liczb + Ciągłość)",
    }
    wf_hits = {k: np.zeros(wf_len, dtype=np.int32) for k in strat_keys}
    wf_logs = {k: [] for k in strat_keys}

    def select_picks_for_step(step_t, v_pos, score_all, score_adapt, w_picks_getter):
        # A: pojedynczy najlepszy zakres długoterminowy
        best_a = int(np.argmax(score_all))
        a1, a2 = w_picks_getter(best_a)

        # B: konsensus TOP 5 (długoterminowy)
        top5_b = np.argsort(-score_all)[:5]
        votes_b = {}
        for wi in top5_b:
            wt = max(0.01, float(score_all[wi]))
            x1, x2 = w_picks_getter(wi)
            votes_b[x1] = votes_b.get(x1, 0.0) + wt * 1.15
            votes_b[x2] = votes_b.get(x2, 0.0) + wt * 1.00
        bb = sorted(votes_b.items(), key=lambda x: (-x[1], x[0]))[:2]
        b1, b2 = bb[0][0], bb[1][0]

        # C: adaptacyjny TOP 5 (1500 + świeża forma 150)
        top5_c = np.argsort(-score_adapt)[:5]
        votes_c = {}
        for wi in top5_c:
            wt = max(0.01, float(score_adapt[wi]))
            x1, x2 = w_picks_getter(wi)
            votes_c[x1] = votes_c.get(x1, 0.0) + wt * 1.15
            votes_c[x2] = votes_c.get(x2, 0.0) + wt * 1.00
        cc = sorted(votes_c.items(), key=lambda x: (-x[1], x[0]))[:2]
        c1, c2 = cc[0][0], cc[1][0]

        # D: Hybryda (głosy TOP 5 adaptacyjnych + impet pozycji + powtarzalność T->T+1 liczby + ciągłość z T-1)
        lt_start_v = max(0, v_pos - history_limit)
        app_cnt = P_app[v_pos] - P_app[lt_start_v]
        rep_cnt = P_rep[v_pos] - P_rep[lt_start_v]
        num_rep_rate = (rep_cnt + 5.714) / (app_cnt + 20.0)

        prev_set = sets_list[step_t - 1] if (step_t > 0 and valid_trans[step_t - 1]) else set()
        max_vote = max(votes_c.values()) if votes_c else 1.0

        cand_scores = {}
        cand_breakdown = {}
        for p in range(20):
            ball = int(nums_mat[step_t, p])
            s_range = votes_c.get(ball, 0.0) / max_vote
            s_pos5 = float(P_pos[v_pos, p] - P_pos[max(0, v_pos - 5), p]) / 5.0
            s_num = (float(num_rep_rate[ball - 1]) - 0.2857) * 4.5
            s_chain = 0.08 if ball in prev_set else 0.0
            total_s = 0.55 * s_range + 0.20 * s_pos5 + 0.17 * s_num + s_chain
            cand_scores[ball] = total_s
            cand_breakdown[ball] = {
                "Poz": p + 1,
                "Glos_zakresow": round(s_range * 100, 1),
                "Impet_poz_5": int(P_pos[v_pos, p] - P_pos[max(0, v_pos - 5), p]),
                "Powt_liczby_pct": round(float(num_rep_rate[ball - 1]) * 100, 1),
                "Powt_z_T1": "TAK" if ball in prev_set else "NIE",
                "Wynik": round(total_s * 100, 1),
            }

        dd = sorted(cand_scores.items(), key=lambda x: (-x[1], x[0]))[:2]
        d1, d2 = dd[0][0], dd[1][0]

        return {
            "A_single_best": (a1, a2),
            "B_top5_consensus": (b1, b2),
            "C_adaptive_top5": (c1, c2),
            "D_hybrid_pos_num": (d1, d2),
        }, {
            "best_a_W": best_a + min_w,
            "top5_b_W": [int(i + min_w) for i in top5_b],
            "top5_c_W": [int(i + min_w) for i in top5_c],
            "cand_breakdown": cand_breakdown,
        }

    for j, idx_i in enumerate(range(warmup, num_eval)):
        t = eval_indices[idx_i]
        v_pos = int(V_pref[t])
        nxt_set = sets_list[t + 1]

        p2_all = w_hit2_pref[:, idx_i] / idx_i
        pb_all = w_balls_pref[:, idx_i] / (2.0 * idx_i)
        score_all = 0.60 * (p2_all / 0.078675) + 0.40 * (pb_all / 0.285714)

        r_start = max(0, idx_i - recent_window)
        denom_rec = idx_i - r_start
        p2_rec = (w_hit2_pref[:, idx_i] - w_hit2_pref[:, r_start]) / denom_rec
        pb_rec = (w_balls_pref[:, idx_i] - w_balls_pref[:, r_start]) / (2.0 * denom_rec)
        score_rec = 0.60 * (p2_rec / 0.078675) + 0.40 * (pb_rec / 0.285714)

        score_adapt = 0.60 * score_all + 0.40 * score_rec

        picks_dict, _ = select_picks_for_step(
            t, v_pos, score_all, score_adapt,
            lambda wi: (int(picks_by_w[wi, idx_i, 0]), int(picks_by_w[wi, idx_i, 1]))
        )

        for sk in strat_keys:
            x1, x2 = picks_dict[sk]
            c = (1 if x1 in nxt_set else 0) + (1 if x2 in nxt_set else 0)
            wf_hits[sk][j] = c
            if j >= wf_len - 35:
                wf_logs[sk].append({
                    "Nr źródłowy": draw_ids[t],
                    "Czas": draw_times[t],
                    "Cel (T+1)": draw_ids[t + 1],
                    "Wybrane 2": f"{x1:02d}, {x2:02d}",
                    "Wynik": f"{c}/2",
                })

    # Podsumowanie strategii z Walk-Forward
    strat_summary_rows = []
    for sk in strat_keys:
        st_s = summarize_hits_array(wf_hits[sk])
        st_s["key"] = sk
        st_s["Strategia"] = strat_names[sk]
        strat_summary_rows.append(st_s)

    df_strats = pd.DataFrame(strat_summary_rows).sort_values(
        by=["Score", "Pct_2z2", "Pct_min1z2"], ascending=False
    ).reset_index(drop=True)

    # 3. AKTUALNE TYPY NA KOLEJNE LOSOWANIE (na bazie t_last = n - 1)
    p2_now = w_hit2_pref[:, num_eval] / num_eval
    pb_now = w_balls_pref[:, num_eval] / (2.0 * num_eval)
    score_all_now = 0.60 * (p2_now / 0.078675) + 0.40 * (pb_now / 0.285714)

    r_start_n = max(0, num_eval - recent_window)
    denom_rec_n = num_eval - r_start_n
    p2_rec_n = (w_hit2_pref[:, num_eval] - w_hit2_pref[:, r_start_n]) / denom_rec_n
    pb_rec_n = (w_balls_pref[:, num_eval] - w_balls_pref[:, r_start_n]) / (2.0 * denom_rec_n)
    score_rec_n = 0.60 * (p2_rec_n / 0.078675) + 0.40 * (pb_rec_n / 0.285714)
    score_adapt_now = 0.60 * score_all_now + 0.40 * score_rec_n

    current_picks, current_meta = select_picks_for_step(
        t_last, v_pos_last, score_all_now, score_adapt_now,
        lambda wi: (now_picks_by_w[wi][0], now_picks_by_w[wi][1])
    )

    df_ranges = pd.DataFrame(range_rows)

    return {
        "df_ranges": df_ranges,
        "df_strats": df_strats,
        "current_picks": current_picks,
        "current_meta": current_meta,
        "details_by_range": details_by_range,
        "wf_logs": wf_logs,
        "excluded_night": excluded_count,
        "evaluated_n": num_eval,
        "wf_len": wf_len,
        "strat_names": strat_names,
    }


# =====================================================================
# INTERFEJS GŁÓWNY (KOMPAKTOWY — PRZYJAZNY DLA SPLIT-SCREEN)
# =====================================================================
df, status_msg = fetch_keno_full_history(target_draws=1650)

col_h1, col_h2 = st.columns([3.2, 1])
with col_h1:
    st.title("🎯 Panel Keno v2 (Zakresy 2–20 + Walk-Forward)")
with col_h2:
    st.write("")
    if st.button("🔄 Odśwież", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

if df.empty:
    st.error(status_msg)
    st.stop()

last_draw = df.iloc[-1]
numbers_str_last = ", ".join(f"{n:02d}" for n in last_draw["numbers_list"])
night_active, now_pl_str = is_night_break_active(last_draw["draw_time"])

st.caption(f"{status_msg} | Czas PL: **{now_pl_str}**")
st.info(f"Ostatnie: **#{last_draw['draw_id']}** ({last_draw['draw_time']}) | **{numbers_str_last}**")

if night_active:
    st.warning(
        "🌙 **Przerwa nocna (23:54 – 06:30).** Po 23:54 nie ma losowań aż do 06:30 — "
        "przejścia nocne są wykluczone z obliczeń."
    )

tab_algo, tab_tables = st.tabs([
    "🤖 Algorytm v2 (Walk-Forward + Zakresy 2–20)",
    "📋 Tabela 1 i Tabela Niebieska 🟦",
])

with tab_algo:
    engine = run_v2_algorithm(df, history_limit=1500, min_w=2, max_w=20, recent_window=150)
    if engine is None:
        st.error("Za mało ciągłych losowań do uruchomienia analizy.")
        st.stop()

    df_ranges = engine["df_ranges"]
    df_strats = engine["df_strats"]
    current_picks = engine["current_picks"]
    current_meta = engine["current_meta"]
    strat_names = engine["strat_names"]

    st.caption(
        f"Historia: **{engine['evaluated_n']}** ciągłych przejść | Test kroczący (Walk-Forward): **{engine['wf_len']}** przejść | "
        f"Pominięte przerwy nocne/luki: **{engine['excluded_night']}**"
    )

    # Wybór strategii (domyślnie: zwycięzca uczciwego testu Walk-Forward!)
    best_wf_key = df_strats.iloc[0]["key"]
    mode_options = ["AUTO (Lider testu Walk-Forward)"] + [strat_names[k] for k in strat_names]
    selected_label = st.selectbox("Wybierz silnik typowania 2 liczb:", options=mode_options, index=0)

    if selected_label.startswith("AUTO"):
        active_key = best_wf_key
    else:
        active_key = [k for k, v in strat_names.items() if v == selected_label][0]

    active_row = df_strats.loc[df_strats["key"] == active_key].iloc[0]
    pick_1, pick_2 = current_picks[active_key]

    # --- KARTA Z 2 LICZBAMI (KOMPAKTOWA POD PÓŁ EKRANU) ---
    st.subheader("🔥 2 liczby na kolejne losowanie")
    st.caption(f"Aktywna strategia: **{strat_names[active_key]}**")

    if active_key == "A_single_best":
        st.caption(f"Źródło: Zakres **{current_meta['best_a_W']}**")
    elif active_key == "B_top5_consensus":
        st.caption(f"Źródło: Konsensus TOP 5 zakresów: **{current_meta['top5_b_W']}**")
    elif active_key == "C_adaptive_top5":
        st.caption(f"Źródło: Adaptacyjne TOP 5 (1500 + forma 150): **{current_meta['top5_c_W']}**")
    else:
        st.caption(
            f"Źródło: Hybryda — TOP 5 adaptacyjnych **{current_meta['top5_c_W']}** "
            f"+ impet pozycji (5 los.) + powtarzalność liczb (1500) + ciągłość z T-1"
        )

    c1, c2 = st.columns(2)
    ball_style = (
        "background: linear-gradient(135deg, #0d253f, #0a4d8c); "
        "border: 2px solid #00aaff; border-radius: 12px; padding: 14px; "
        "text-align: center; box-shadow: 0 0 12px rgba(0, 170, 255, 0.3);"
    )
    with c1:
        st.markdown(
            f"<div style='{ball_style}'><div style='font-size:12px; color:#9cd3ff;'>LICZBA #1</div>"
            f"<div style='font-size:44px; font-weight:800; color:#ffffff;'>{pick_1:02d}</div></div>",
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f"<div style='{ball_style}'><div style='font-size:12px; color:#9cd3ff;'>LICZBA #2</div>"
            f"<div style='font-size:44px; font-weight:800; color:#ffffff;'>{pick_2:02d}</div></div>",
            unsafe_allow_html=True,
        )

    # Metryki 2x2 (nie ucinają się w split-screenie!)
    mc1, mc2 = st.columns(2)
    mc1.metric(
        "Realna skuteczność 2/2 (Walk-Forward)",
        f"{active_row['Pct_2z2']:.2f}% ({int(active_row['Traf_2z2'])}/{int(active_row['N'])})",
        delta=f"{active_row['Pct_2z2'] - 7.87:+.2f}% vs teoria (7.87%)",
    )
    mc2.metric(
        "Skuteczność min. 1/2 (Walk-Forward)",
        f"{active_row['Pct_min1z2']:.2f}%",
        delta=f"{active_row['Pct_min1z2'] - 49.28:+.2f}% vs teoria (49.28%)",
    )

    mg1, mg2 = st.columns(2)
    mg1.metric(
        "Aktualny / Średni odstęp (2/2)",
        f"{int(active_row['Akt_odstep_2z2'])} / {active_row['Sr_odstep_2z2']:.1f} los.",
        delta=f"Max: {int(active_row['Max_odstep_2z2'])} | Med: {active_row['Med_odstep_2z2']:.1f}",
        delta_color="off",
    )
    mg2.metric(
        "Aktualny / Średni odstęp (min. 1/2)",
        f"{int(active_row['Akt_odstep_1z2'])} / {active_row['Sr_odstep_1z2']:.2f} los.",
        delta=f"Max: {int(active_row['Max_odstep_1z2'])} | Seria: {int(active_row['Seria_min1z2'])}",
        delta_color="off",
    )

    # --- PORÓWNANIE 4 STRATEGII W TEŚCIE WALK-FORWARD ---
    st.divider()
    st.subheader("🧪 Uczciwy test Walk-Forward (Out-of-Sample) — porównanie 4 strategii")
    st.caption(
        "W każdym losowaniu strategia podejmuje decyzję wyłącznie na danych wcześniejszych, "
        "dzięki czemu wynik pokazuje realną skuteczność bez dopasowywania się po fakcie."
    )

    strat_tbl = df_strats[[
        "Strategia", "Score", "Pct_2z2", "Pct_min1z2", "Skut_liczb_pct",
        "Akt_odstep_2z2", "Sr_odstep_2z2", "Max_odstep_2z2", "Akt_odstep_1z2"
    ]].copy()
    strat_tbl["Typ teraz"] = df_strats["key"].map(lambda k: f"{current_picks[k][0]:02d}, {current_picks[k][1]:02d}")

    st.dataframe(
        strat_tbl,
        column_config={
            "Score": st.column_config.NumberColumn("Score", format="%.1f", width="small"),
            "Pct_2z2": st.column_config.NumberColumn("% 2/2", format="%.2f%%", width="small"),
            "Pct_min1z2": st.column_config.NumberColumn("% 1/2+", format="%.2f%%", width="small"),
            "Skut_liczb_pct": st.column_config.NumberColumn("% liczb", format="%.2f%%", width="small"),
            "Akt_odstep_2z2": st.column_config.NumberColumn("Odst. 2/2", width="small"),
            "Sr_odstep_2z2": st.column_config.NumberColumn("Śr. 2/2", format="%.1f", width="small"),
            "Max_odstep_2z2": st.column_config.NumberColumn("Max 2/2", width="small"),
            "Akt_odstep_1z2": st.column_config.NumberColumn("Odst. 1/2+", width="small"),
        },
        hide_index=True,
        use_container_width=True,
    )

    # --- DLACZEGO HYBRYDA WYBRAŁA TE LICZBY (RANKING 20 KANDYDATÓW) ---
    with st.expander("🔎 Ranking 20 liczb z ostatniego losowania (składowe oceny Hybrydy)", expanded=False):
        bd_rows = []
        for ball, info in current_meta["cand_breakdown"].items():
            bd_rows.append({"Liczba": ball, **info})
        df_bd = pd.DataFrame(bd_rows).sort_values(by="Wynik", ascending=False).reset_index(drop=True)
        st.dataframe(df_bd, hide_index=True, use_container_width=True, height=380)

    # --- RANKING ZAKRESÓW 2..20 ---
    st.divider()
    st.subheader("📊 Ranking zakresów 2–20 (1500 losowań + forma z ostatnich 150)")
    ranked_ranges = df_ranges.sort_values(by=["Score_Adapt", "Score_1500"], ascending=False).reset_index(drop=True)
    ranked_ranges.insert(0, "Rank", range(1, len(ranked_ranges) + 1))

    disp_r = ranked_ranges[[
        "Rank", "Zakres", "Score_Adapt", "Score_1500", "Score_150",
        "Pct_2z2", "Pct_2z2_150", "Pct_min1z2",
        "Akt_odstep_2z2", "Sr_odstep_2z2", "Max_odstep_2z2",
        "Akt_odstep_1z2", "Sr_odstep_1z2", "Liczba_1", "Liczba_2"
    ]].copy()
    disp_r["Typ"] = disp_r.apply(lambda r: f"{int(r['Liczba_1']):02d}, {int(r['Liczba_2']):02d}", axis=1)
    disp_r = disp_r.drop(columns=["Liczba_1", "Liczba_2"])

    st.dataframe(
        disp_r,
        column_config={
            "Rank": st.column_config.NumberColumn("#", width="small"),
            "Zakres": st.column_config.NumberColumn("W", width="small"),
            "Score_Adapt": st.column_config.NumberColumn("Adapt", format="%.1f", width="small"),
            "Score_1500": st.column_config.NumberColumn("S.1500", format="%.1f", width="small"),
            "Score_150": st.column_config.NumberColumn("S.150", format="%.1f", width="small"),
            "Pct_2z2": st.column_config.NumberColumn("2/2 (1500)", format="%.2f%%", width="small"),
            "Pct_2z2_150": st.column_config.NumberColumn("2/2 (150)", format="%.2f%%", width="small"),
            "Pct_min1z2": st.column_config.NumberColumn("1/2+", format="%.2f%%", width="small"),
            "Akt_odstep_2z2": st.column_config.NumberColumn("Odst.2/2", width="small"),
            "Sr_odstep_2z2": st.column_config.NumberColumn("Śr.2/2", format="%.1f", width="small"),
            "Max_odstep_2z2": st.column_config.NumberColumn("Max 2/2", width="small"),
            "Akt_odstep_1z2": st.column_config.NumberColumn("Odst.1/2+", width="small"),
            "Sr_odstep_1z2": st.column_config.NumberColumn("Śr.1/2+", format="%.2f", width="small"),
        },
        hide_index=True,
        use_container_width=True,
        height=460,
    )

    with st.expander(f"📜 Ostatnie 35 losowań testu Walk-Forward ({strat_names[active_key]})", expanded=False):
        st.dataframe(pd.DataFrame(engine["wf_logs"][active_key][::-1]), hide_index=True, use_container_width=True, height=360)


# =====================================================================
# ZAKŁADKA 2: TABELA 1 + PRZYWRÓCONA TABELA NIEBIESKA (Z FILTREM NOCNYM)
# =====================================================================
def render_keno_tables(section_id=1, default_top_val=14):
    top_ranges = [2, 3, 4, 5, 8, 10, 11, 14, 15, 20, 25, 30, 50]
    available_top = [opt for opt in top_ranges if opt <= len(df)] or [len(df)]
    default_idx = available_top.index(default_top_val) if default_top_val in available_top else 0

    selected_window = st.radio(
        "1️⃣ Zakres analizy dla Tabeli 1 i Tabeli Niebieskiej:",
        options=available_top,
        index=default_idx,
        horizontal=True,
        key=f"top_win_radio_{section_id}",
    )

    df_window = df.tail(selected_window).copy().reset_index(drop=True)
    win_valid = compute_valid_transitions(df_window)

    st.subheader(f"📋 1. Tabela Losowań Keno (ostatnie {selected_window})")
    st.caption("⬜ Kwadrat: trafienie w T+1 | 🔴 Kółko: trafienie z T-1 (przerwy nocne pominięte)")

    total_rows = len(df_window)
    headers_cols_html = "".join([
        f"<th style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 30px; border-right: 1px solid #2a2e39;'>{col_i}</th>"
        for col_i in range(1, 21)
    ])

    table_rows_html = []
    for idx in range(total_rows - 1, -1, -1):
        row = df_window.iloc[idx]
        nums = row["numbers_list"]
        next_set = df_window.iloc[idx + 1]["numbers_set"] if (idx + 1 < total_rows and win_valid[idx]) else set()
        prev_set = df_window.iloc[idx - 1]["numbers_set"] if (idx - 1 >= 0 and win_valid[idx - 1]) else set()

        cells_html = []
        for n in nums:
            is_source = (n in next_set)
            is_hit = (n in prev_set)
            if is_source and is_hit:
                cell = (
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;"
                    f"border:2px solid #fff;border-radius:4px;box-sizing:border-box;'>"
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;"
                    f"border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.3);color:#ff5555;font-weight:bold;font-size:11px;'>"
                    f"{n:02d}</span></span>"
                )
            elif is_source:
                cell = (
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;"
                    f"border:2px solid #fff;border-radius:4px;background:rgba(255,255,255,0.08);color:#fff;font-weight:bold;font-size:11px;'>"
                    f"{n:02d}</span>"
                )
            elif is_hit:
                cell = (
                    f"<span style='display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;"
                    f"border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.25);color:#ff5555;font-weight:bold;font-size:11px;'>"
                    f"{n:02d}</span>"
                )
            else:
                cell = f"<span style='color:#a8b0c0;font-size:11px;'>{n:02d}</span>"
            cells_html.append(f"<td style='padding:4px 2px;text-align:center;border-right:1px solid #232731;'>{cell}</td>")

        table_rows_html.append(
            f"<tr style='border-bottom:1px solid #262a34;'>"
            f"<td style='padding:6px;font-weight:bold;color:#fff;white-space:nowrap;font-size:11px;'>{row['draw_id']}</td>"
            f"<td style='padding:6px;color:#9da3af;white-space:nowrap;font-size:11px;'>{row['draw_time']}</td>"
            f"{''.join(cells_html)}</tr>"
        )

    html_t1 = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#0e1117;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}}
    .wrap{{max-height:460px;overflow:auto;border:1px solid #333945;border-radius:8px;}}
    table{{width:100%;border-collapse:collapse;}}
    thead{{position:sticky;top:0;background:#161922;z-index:10;border-bottom:2px solid #333945;}}
    th{{padding:6px;text-align:left;color:#e6e6e6;font-size:11px;}}
    </style></head><body><div class="wrap"><table><thead><tr>
    <th style="width:72px;">Nr</th><th style="width:50px;">Czas</th>{headers_cols_html}
    </tr></thead><tbody>{''.join(table_rows_html)}</tbody></table></div></body></html>
    """
    components.html(html_t1, height=480, scrolling=False)

    # --- TABELA NIEBIESKA (STOS LIDERÓW Z FILTREM PRZERWY NOCNEJ) ---
    st.divider()
    st.subheader("🟦 2. Tabela Niebieska (Stos Liderów — bez przejść nocnych)")
    blue_steps = st.radio("Liczba losowań w Tabeli Niebieskiej:", options=[15, 20, 25, 30], index=0, horizontal=True)

    all_valid = compute_valid_transitions(df)
    all_sets = df["numbers_set"].tolist()
    all_lists = df["numbers_list"].tolist()
    all_ids = df["draw_id"].tolist()
    all_times = df["draw_time"].tolist()
    total_n = len(df)

    valid_k = np.where(all_valid)[0]
    V_pref = np.concatenate([[0], np.cumsum(all_valid.astype(np.int32))])
    H_v = np.zeros((len(valid_k), 20), dtype=np.int32)
    for vi, k in enumerate(valid_k):
        ns = all_sets[k + 1]
        rl = all_lists[k]
        for p in range(20):
            if rl[p] in ns:
                H_v[vi, p] = 1
    P_v = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(H_v, axis=0)])

    start_blue = max(selected_window, total_n - 1 - blue_steps)
    win_steps = max(1, selected_window - 1)
    pos_idx = np.arange(20)

    headers_blue = "".join([
        f"<th style='padding:6px 2px;text-align:center;color:#4da6ff;font-size:11px;width:40px;border-right:1px solid #2a2e39;'>M.{i}</th>"
        for i in range(1, 21)
    ])

    blue_rows = []
    for t in range(total_n - 1, start_blue - 1, -1):
        v_pos = int(V_pref[t])
        if v_pos < win_steps:
            continue
        wh = P_v[v_pos] - P_v[v_pos - win_steps]
        order = np.lexsort((pos_idx, -wh))
        is_latest = (t == total_n - 1)
        is_valid_next = (not is_latest) and bool(all_valid[t])
        nxt_set = all_sets[t + 1] if is_valid_next else set()

        row_hits = 0
        cells = []
        for rank_i, p in enumerate(order):
            ball = int(all_lists[t][p])
            ptag = f"<span style='font-size:8px;color:#7c8698;display:block;line-height:9px;'>P{p+1:02d}</span>"
            if is_latest:
                c_html = f"<div style='display:flex;flex-direction:column;align-items:center;'><span style='color:#ffd166;font-weight:bold;font-size:11px;'>{ball:02d}</span>{ptag}</div>"
            elif is_valid_next and ball in nxt_set:
                row_hits += 1
                c_html = (
                    f"<div style='display:inline-flex;flex-direction:column;align-items:center;justify-content:center;"
                    f"width:34px;height:28px;border:2px solid #00aaff;border-radius:4px;background:rgba(0,170,255,0.35);"
                    f"color:#fff;font-weight:bold;font-size:11px;box-sizing:border-box;'>"
                    f"<span style='line-height:11px;'>{ball:02d}</span>{ptag}</div>"
                )
            else:
                c_html = f"<div style='display:flex;flex-direction:column;align-items:center;'><span style='color:#a8b0c0;font-size:11px;'>{ball:02d}</span>{ptag}</div>"
            cells.append(f"<td style='padding:3px 1px;text-align:center;border-right:1px solid #232731;'>{c_html}</td>")

        if is_latest:
            sum_td = "<td style='padding:4px 6px;text-align:center;font-weight:bold;font-size:11px;color:#ffd166;border-left:2px solid #333945;'>⏳</td>"
        elif not is_valid_next:
            sum_td = "<td style='padding:4px 6px;text-align:center;font-size:11px;color:#888;border-left:2px solid #333945;'>🌙</td>"
        else:
            sum_td = f"<td style='padding:4px 6px;text-align:center;font-weight:bold;font-size:12px;color:#00aaff;border-left:2px solid #333945;'>{row_hits}</td>"

        blue_rows.append(
            f"<tr style='border-bottom:1px solid #262a34;'>"
            f"<td style='padding:6px;font-weight:bold;color:#fff;white-space:nowrap;font-size:11px;'>{all_ids[t]}</td>"
            f"<td style='padding:6px;color:#9da3af;white-space:nowrap;font-size:11px;'>{all_times[t]}</td>"
            f"{''.join(cells)}{sum_td}</tr>"
        )

    html_blue = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#0e1117;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}}
    .wrap{{max-height:480px;overflow:auto;border:1px solid #333945;border-radius:8px;}}
    table{{width:100%;border-collapse:collapse;}}
    thead{{position:sticky;top:0;background:#161922;z-index:10;border-bottom:2px solid #333945;}}
    th{{padding:6px 4px;text-align:left;color:#e6e6e6;font-size:11px;}}
    </style></head><body><div class="wrap"><table><thead><tr>
    <th style="width:70px;">Nr</th><th style="width:48px;">Czas</th>{headers_blue}
    <th style="width:48px;text-align:center;color:#00aaff;">🟦</th>
    </tr></thead><tbody>{''.join(blue_rows)}</tbody></table></div></body></html>
    """
    components.html(html_blue, height=500, scrolling=False)


with tab_tables:
    render_keno_tables(section_id=1, default_top_val=14)
