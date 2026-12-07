import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import requests
from bs4 import BeautifulSoup
import re
import datetime

st.set_page_config(page_title="Panel Analityczny Keno (Live)", layout="wide")

@st.cache_data(ttl=60)
def fetch_keno_full_history(target_draws=1100):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    session = requests.Session()
    session.headers.update(headers)
    
    records = []
    seen_ids = set()
    
    urls = ["https://wynikikeno.pl/"]
    now = datetime.datetime.now()
    for days_back in range(0, 6):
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
                block_end = id_matches[idx_m + 1].start() if (idx_m + 1 < len(id_matches)) else min(len(full_text), block_start + 450)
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
                        "numbers_set": set(keno_sorted)
                    }
                    for i in range(20):
                        rec[f"pos_{i+1}"] = keno_sorted[i]
                    records.append(rec)
                    
        except Exception:
            continue

    if records:
        df = pd.DataFrame(records)
        df["nr_int"] = pd.to_numeric(df["draw_id"], errors="coerce")
        df = df.sort_values(by="nr_int").drop(columns=["nr_int"]).reset_index(drop=True)
        return df, f"🟢 Załadowano {len(df)} autentycznych losowań Keno"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych."

# --- POBIERANIE DANYCH ---
df, status_msg = fetch_keno_full_history(target_draws=1100)

st.title("🎯 Panel Analityczny Keno (Stabilizacja Pozycji ⬜ ➔ 🟦)")

if df.empty:
    st.error(status_msg)
    if st.button("Spróbuj ponownie"):
        st.cache_data.clear()
        st.rerun()
    st.stop()

st.caption(status_msg)
last_draw = df.iloc[-1]
numbers_str_last = ", ".join(f"{n:02d}" for n in last_draw["numbers_list"])
st.info(f"Ostatnie losowanie: **#{last_draw['draw_id']}** (godz. **{last_draw['draw_time']}**) | Liczby: **{numbers_str_last}**")


# =====================================================================
# FUNKCJA GENERUJĄCA SEKCJĘ (TABELA 1 + STABILIZOWANA TABELA 2 NIEBIESKA)
# =====================================================================
def render_keno_section(section_id=1, default_top_val=20):
    st.divider()
    
    top_ranges = [11, 15, 20, 25, 30, 50, 100, ]
    available_top = [opt for opt in top_ranges if opt <= len(df)]
    if not available_top:
        available_top = [len(df)]
        
    default_top_idx = available_top.index(15) if default_top_val in available_top else 0

    selected_window = st.radio(
        "1️⃣ Wybierz zakres analizy dla Pierwszej Tabeli:",
        options=available_top,
        index=default_top_idx,
        horizontal=True,
        key=f"top_win_radio_{section_id}"
    )
    
    df_window = df.tail(selected_window).copy().reset_index(drop=True)
    
    col_draws, col_stats = st.columns([1.6, 0.9], gap="large")
    
    # -----------------------------------------------------------------
    # POZIOM 1: TABELA LOSOWAŃ KENO (BIAŁE KWADRATY I CZERWONE KÓŁKA)
    # -----------------------------------------------------------------
    with col_draws:
        st.subheader(f"📋 1. Tabela Losowań Keno (ostatnie {selected_window})")
        st.caption("⬜ **Kwadrat**: liczba na pozycji dająca trafienie w T+1 | 🔴 **Czerwone kółko**: trafienie z losowania T-1")
        
        total_rows = len(df_window)
        table_rows_html = []
        
        headers_cols_html = "".join([
            f"<th style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 30px; border-right: 1px solid #2a2e39;'>{col_i}</th>" 
            for col_i in range(1, 21)
        ])

        for idx in range(total_rows - 1, -1, -1):
            row = df_window.iloc[idx]
            d_id = row["draw_id"]
            d_time = row["draw_time"]
            nums = row["numbers_list"]
            
            next_set = df_window.iloc[idx + 1]["numbers_set"] if idx + 1 < total_rows else set()
            prev_set = df_window.iloc[idx - 1]["numbers_set"] if idx - 1 >= 0 else set()
            
            cells_html = []
            for n in nums:
                is_source = (n in next_set)
                is_hit = (n in prev_set)
                
                if is_source and is_hit:
                    cell_content = (
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; margin:1px; box-sizing:border-box;'>"
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:20px; height:20px; border:2px solid #ff3333; border-radius:50%; "
                        f"background-color:rgba(255, 51, 51, 0.3); color:#ff5555; font-weight:bold; font-size:11px; box-sizing:border-box;'>"
                        f"{n:02d}</span></span>"
                    )
                elif is_source:
                    cell_content = (
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; "
                        f"background-color:rgba(255, 255, 255, 0.08); color:#ffffff; font-weight:bold; "
                        f"font-size:11px; margin:1px; box-sizing:border-box;'>{n:02d}</span>"
                    )
                elif is_hit:
                    cell_content = (
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:24px; height:24px; border:2px solid #ff3333; border-radius:50%; "
                        f"background-color:rgba(255, 51, 51, 0.25); color:#ff5555; font-weight:bold; "
                        f"font-size:11px; margin:1px; box-sizing:border-box;'>{n:02d}</span>"
                    )
                else:
                    cell_content = f"<span style='color:#a8b0c0; font-size:11px;'>{n:02d}</span>"
                    
                cells_html.append(f"<td style='padding: 4px 2px; text-align: center; border-right: 1px solid #232731;'>{cell_content}</td>")
                
            row_html = f"""
            <tr style='border-bottom: 1px solid #262a34;'>
                <td style='padding: 6px 6px; font-weight: bold; color: #ffffff; white-space: nowrap; font-size: 11px;'>{d_id}</td>
                <td style='padding: 6px 6px; color: #9da3af; white-space: nowrap; font-size: 11px;'>{d_time}</td>
                {''.join(cells_html)}
            </tr>
            """
            table_rows_html.append(row_html)
            
        full_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ margin: 0; padding: 0; background-color: #0e1117; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
                .table-container {{ max-height: 580px; overflow-y: auto; overflow-x: auto; border: 1px solid #333945; border-radius: 8px; }}
                table {{ width: 100%; border-collapse: collapse; }}
                thead {{ position: sticky; top: 0; background-color: #161922; z-index: 10; border-bottom: 2px solid #333945; }}
                th {{ padding: 8px 6px; text-align: left; color: #e6e6e6; font-size: 12px; }}
            </style>
        </head>
        <body>
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th style="width: 75px;">Nr</th>
                            <th style="width: 55px;">Czas</th>
                            {headers_cols_html}
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(table_rows_html)}
                    </tbody>
                </table>
            </div>
        </body>
        </html>
        """
        components.html(full_html, height=600, scrolling=False)

    with col_stats:
        st.subheader(f"📊 1. Analiza pozycji (Trafienia T+1 z {selected_window})")
        
        sets_list = df_window["numbers_set"].tolist()
        total_transitions = len(df_window) - 1
        
        pos_stats = []
        for i in range(1, 21):
            pos_col = f"pos_{i}"
            pos_values = df_window[pos_col].tolist()
            
            repeat_t1_count = 0
            if total_transitions > 0:
                for k in range(total_transitions):
                    val_at_pos = pos_values[k]
                    next_draw_set = sets_list[k + 1]
                    if val_at_pos in next_draw_set:
                        repeat_t1_count += 1
                repeat_pct = (repeat_t1_count / total_transitions) * 100
            else:
                repeat_pct = 0.0

            series = df_window[pos_col]
            if not series.empty:
                mode_val = series.mode().iloc[0]
                most_common_cnt = int((series == mode_val).sum())
            else:
                mode_val = "-"
                most_common_cnt = 0
            
            pos_stats.append({
                "orig_pos_num": i,
                "Pozycja": f"Poz. {i:02d}",
                "raw_hits": repeat_t1_count,
                "Trafienia T+1": f"{repeat_t1_count} ({repeat_pct:.1f}%)",
                "Ostatnia": int(last_draw[pos_col]),
                "Najczęstsza": f"{mode_val} (x{most_common_cnt})",
                "Średnia": round(series.mean(), 1)
            })
            
        df_pos_stats_full = pd.DataFrame(pos_stats).sort_values(
            by="raw_hits", ascending=False, kind="mergesort"
        ).reset_index(drop=True)
        
        df_pos_stats = df_pos_stats_full.drop(columns=["raw_hits", "orig_pos_num"])
        
        st.dataframe(
            df_pos_stats,
            column_config={
                "Pozycja": st.column_config.TextColumn("Pozycja", width="small"),
                "Trafienia T+1": st.column_config.TextColumn("Trafienia T+1", width="small"),
                "Ostatnia": st.column_config.NumberColumn("Ostatnia", width="small"),
                "Najczęstsza": st.column_config.TextColumn("Najczęstsza", width="small"),
                "Średnia": st.column_config.NumberColumn("Średnia", format="%.1f", width="small")
            },
            hide_index=True,
            use_container_width=True,
            height=600,
            key=f"pos_stats_tbl_{section_id}"
        )

    # -----------------------------------------------------------------
    # POZIOM 2: DRUGA TABELA (NIEBIESKA 🟦) — ZACHOWYWANIE POZYCJI
    # -----------------------------------------------------------------
    st.divider()
    st.subheader("🟦 2. Tabela Niebieska: Śledzenie pozycji bez przemieszania")
    
    col_opt1, col_opt2 = st.columns([1.8, 1])
    with col_opt1:
        stabilization_mode = st.radio(
            "Wybierz sposób utrzymania pozycji w Tabeli Niebieskiej:",
            options=[
                "Tryb B (Stos liderów): Nowy lider wchodzi na pozycję, poprzedni zostaje pod nim (z etykietą P..)",
                "Tryb A (Stałe kolumny): Pozycje zakotwiczone na starcie zostają w swojej kolumnie do końca"
            ],
            index=0,
            key=f"stab_mode_{section_id}"
        )
    with col_opt2:
        blue_steps = st.radio(
            "Liczba losowań w Tabeli Niebieskiej:",
            options=[15, 20, 25, 30],
            index=0,
            horizontal=True,
            key=f"blue_steps_{section_id}"
        )

    rolling_window = int(selected_window)
    all_sets = df["numbers_set"].tolist()
    all_lists = df["numbers_list"].tolist()
    all_ids = df["draw_id"].tolist()
    all_times = df["draw_time"].tolist()
    total_df_rows = len(df)

    start_idx_blue = max(rolling_window - 1, total_df_rows - 1 - blue_steps)

    # Funkcja pomocnicza wyliczająca ranking 1..20 w dowolnym punkcie t
    def get_ranking_at_step(t_idx):
        if t_idx == total_df_rows - 1:
            return [
                {
                    "orig_pos": int(r_row["orig_pos_num"]),
                    "raw_hits": int(r_row["raw_hits"]),
                    "ball": int(r_row["Ostatnia"])
                }
                for _, r_row in df_pos_stats_full.iterrows()
            ]
        win_start = t_idx - rolling_window + 1
        win_end = t_idx + 1
        win_sets = all_sets[win_start:win_end]
        win_lists = all_lists[win_start:win_end]
        total_trans = len(win_sets) - 1
        nums_t = all_lists[t_idx]
        
        pos_temp = []
        for i in range(1, 21):
            p_idx = i - 1
            repeat_t1_count = sum(1 for k in range(total_trans) if win_lists[k][p_idx] in win_sets[k + 1])
            pos_temp.append({
                "orig_pos": i,
                "raw_hits": repeat_t1_count,
                "ball": nums_t[p_idx]
            })
        df_step = pd.DataFrame(pos_temp).sort_values(by="raw_hits", ascending=False, kind="mergesort").reset_index(drop=True)
        return df_step.to_dict("records")

    # Jeśli wybrano Tryb A: ustalamy kolejność pozycji raz w punkcie startowym (start_idx_blue)
    anchored_order = [item["orig_pos"] for item in get_ranking_at_step(start_idx_blue)]

    rolling_rows_html = []
    col_blue_hits = {r: 0 for r in range(1, 21)}
    orig_pos_blue_hits = {p: 0 for p in range(1, 21)}
    orig_pos_appearances = {p: 0 for p in range(1, 21)}
    latest_col_data = {}
    evaluated_draws_count = 0

    is_mode_b = stabilization_mode.startswith("Tryb B")

    if is_mode_b:
        headers_rolling_html = "".join([
            f"<th style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 42px; border-right: 1px solid #2a2e39;'>M.{col_i}</th>" 
            for col_i in range(1, 21)
        ])
    else:
        headers_rolling_html = "".join([
            f"<th title='Zakotwiczona oryginalna Poz. {anchored_order[col_i-1]:02d}' style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 38px; border-right: 1px solid #2a2e39;'>"
            f"{col_i}<br><span style='font-size:9px; color:#8a94a6;'>(P{anchored_order[col_i-1]:02d})</span></th>" 
            for col_i in range(1, 21)
        ])

    for t in range(total_df_rows - 1, start_idx_blue - 1, -1):
        is_latest_unverified = (t == total_df_rows - 1)
        next_draw_set = all_sets[t + 1] if not is_latest_unverified else set()
        nums_t = all_lists[t]

        if not is_latest_unverified:
            evaluated_draws_count += 1

        if is_mode_b:
            # TRYB B: W każdym wierszu na pozycję 1..20 wchodzi aktualny lider tego miejsca,
            # a poprzedni lider zostaje w wierszu pod nim (widać jego numer P.. i czy trafił w T+1)
            step_ranking = get_ranking_at_step(t)
        else:
            # TRYB A: Kolumny 1..20 trzymają na stałe pozycje ustalone na starcie testu
            step_ranking = [
                {
                    "orig_pos": orig_p,
                    "raw_hits": 0,
                    "ball": nums_t[orig_p - 1]
                }
                for orig_p in anchored_order
            ]

        row_blue_count = 0
        cells_html = []

        for rank_idx, item in enumerate(step_ranking):
            col_nr = rank_idx + 1
            ball_val = int(item["ball"])
            orig_pos = int(item["orig_pos"])
            pos_tag = f"<span style='font-size:8px; color:#7c8698; display:block; line-height:9px;'>P{orig_pos:02d}</span>" if is_mode_b else ""

            if is_latest_unverified:
                latest_col_data[col_nr] = {"ball": ball_val, "orig_pos": orig_pos}
                cell_content = (
                    f"<div style='display:flex; flex-direction:column; align-items:center;'>"
                    f"<span style='color:#ffd166; font-weight:bold; font-size:11px;'>{ball_val:02d}</span>"
                    f"{pos_tag}</div>"
                )
            else:
                orig_pos_appearances[orig_pos] += 1
                is_hit = (ball_val in next_draw_set)
                if is_hit:
                    col_blue_hits[col_nr] += 1
                    orig_pos_blue_hits[orig_pos] += 1
                    row_blue_count += 1
                    cell_content = (
                        f"<div title='Miejsce {col_nr} | Oryg. Poz. {orig_pos:02d} | Liczba {ball_val:02d} TRAFIONA w #{all_ids[t+1]}' "
                        f"style='display:inline-flex; flex-direction:column; align-items:center; justify-content:center; "
                        f"width:34px; height:28px; border:2px solid #00aaff; border-radius:4px; "
                        f"background-color:rgba(0, 170, 255, 0.35); color:#ffffff; font-weight:bold; "
                        f"font-size:11px; margin:1px; box-sizing:border-box; box-shadow: 0 0 5px rgba(0,170,255,0.6);'>"
                        f"<span style='line-height:11px;'>{ball_val:02d}</span>"
                        f"{pos_tag}</div>"
                    )
                else:
                    cell_content = (
                        f"<div title='Miejsce {col_nr} | Oryg. Poz. {orig_pos:02d}' "
                        f"style='display:flex; flex-direction:column; align-items:center;'>"
                        f"<span style='color:#a8b0c0; font-size:11px;'>{ball_val:02d}</span>"
                        f"{pos_tag}</div>"
                    )

            cells_html.append(f"<td style='padding: 3px 1px; text-align: center; border-right: 1px solid #232731;'>{cell_content}</td>")

        d_id = all_ids[t]
        d_time = all_times[t]

        if is_latest_unverified:
            sum_cell_html = "<td style='padding: 4px 6px; text-align: center; font-weight: bold; font-size: 11px; color: #ffd166; border-left: 2px solid #333945;'>⏳ W grze</td>"
        else:
            badge_color = "#00aaff" if row_blue_count > 0 else "#6c7385"
            badge_bg = "rgba(0, 170, 255, 0.18)" if row_blue_count > 0 else "transparent"
            sum_cell_html = f"<td style='padding: 4px 6px; text-align: center; font-weight: bold; font-size: 12px; color: {badge_color}; background-color: {badge_bg}; border-left: 2px solid #333945;'>{row_blue_count}</td>"

        row_html = f"""
        <tr style='border-bottom: 1px solid #262a34;'>
            <td style='padding: 6px 6px; font-weight: bold; color: #ffffff; white-space: nowrap; font-size: 11px;'>{d_id}</td>
            <td style='padding: 6px 6px; color: #9da3af; white-space: nowrap; font-size: 11px;'>{d_time}</td>
            {''.join(cells_html)}
            {sum_cell_html}
        </tr>
        """
        rolling_rows_html.append(row_html)

    col_roll_tab, col_roll_pos = st.columns([1.6, 0.9], gap="large")
    
    with col_roll_tab:
        if is_mode_b:
            st.markdown(f"#### 📋 2. Tabela Losowań 🟦 — Stos Liderów (ostatnie {blue_steps} losowań)")
            st.caption("Gdy w nowym losowaniu inna pozycja ma najwięcej trafień, wskakuje na górę (np. na `M.1`), a poprzednia **zostaje dokładnie w wierszu pod nią** wraz z podpisem `P..` (np. `P10`, wyżej `P15`) i jest sprawdzana na kolejne losowanie.")
        else:
            st.markdown(f"#### 📋 2. Tabela Losowań 🟦 — Stałe Zakotwiczone Pozycje (ostatnie {blue_steps} losowań)")
            st.caption("Pozycje wyłonione na początku badanego okresu **zostają w swoich kolumnach do samego końca**, bez przeskakiwania między miejscami.")

        rolling_full_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ margin: 0; padding: 0; background-color: #0e1117; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
                .table-container {{ max-height: 600px; overflow-y: auto; overflow-x: auto; border: 1px solid #333945; border-radius: 8px; }}
                table {{ width: 100%; border-collapse: collapse; }}
                thead {{ position: sticky; top: 0; background-color: #161922; z-index: 10; border-bottom: 2px solid #333945; }}
                th {{ padding: 6px 4px; text-align: left; color: #e6e6e6; font-size: 11px; }}
            </style>
        </head>
        <body>
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th style="width: 70px;">Nr</th>
                            <th style="width: 50px;">Czas</th>
                            {headers_rolling_html}
                            <th style="width: 55px; text-align: center; color: #00aaff;">🟦 Suma</th>
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(rolling_rows_html)}
                    </tbody>
                </table>
            </div>
        </body>
        </html>
        """
        components.html(rolling_full_html, height=620, scrolling=False)

    with col_roll_pos:
        st.markdown(f"#### 📊 2. Tabela Pozycji Trafień 🟦 (z {blue_steps} losowań)")
        st.caption("Zestawienie trafień dla poszczególnych miejsc (1–20) z pokazaniem, która pozycja zajmuje dane miejsce teraz oraz ile ma trafień.")
        
        pos_summary_rows = []
        for r in range(1, 21):
            b_hits = col_blue_hits[r]
            eff_pct = (b_hits / evaluated_draws_count * 100.0) if evaluated_draws_count > 0 else 0.0
            curr_info = latest_col_data.get(r, {"ball": 0, "orig_pos": r})
            curr_ball = curr_info["ball"]
            orig_p = curr_info["orig_pos"]
            
            # Ile razy sama oryginalna pozycja (np. Poz. 10) trafiła w całym okresie 15 losowań (nawet gdy spadła niżej)
            orig_total_hits = orig_pos_blue_hits[orig_p]
            
            pos_summary_rows.append({
                "Miejsce": f"Miejsce {r:02d}",
                "raw_blue": b_hits,
                "🟦 Trafienia miejsca": f"{b_hits} ({eff_pct:.1f}%)",
                "Aktualna Poz.": f"Poz. {orig_p:02d}",
                "Trafienia tej Poz.": f"{orig_total_hits}/{evaluated_draws_count}",
                "Teraz w grze": int(curr_ball)
            })
            
        df_roll_pos = pd.DataFrame(pos_summary_rows).sort_values(
            by="raw_blue", ascending=False, kind="mergesort"
        ).drop(columns=["raw_blue"])
        
        st.dataframe(
            df_roll_pos,
            column_config={
                "Miejsce": st.column_config.TextColumn("Miejsce (1-20)", width="small"),
                "🟦 Trafienia miejsca": st.column_config.TextColumn("🟦 Trafienia kolumny", width="small"),
                "Aktualna Poz.": st.column_config.TextColumn("Jaka pozycja teraz", width="small"),
                "Trafienia tej Poz.": st.column_config.TextColumn("Stałe traf. pozycji", width="small"),
                "Teraz w grze": st.column_config.NumberColumn("W grze", width="small"),
            },
            hide_index=True,
            use_container_width=True,
            height=620,
            key=f"roll_pos_tbl_{section_id}"
        )


# =====================================================================
# WYWOŁANIE GŁÓWNEJ SEKCJI (Domyślnie 20 dla Tabeli 1, 15 dla Niebieskiej)
# =====================================================================
render_keno_section(section_id=1, default_top_val=20)










# =====================================================================
# MODUŁ ALGORYTMU PREDYKCYJNEGO V39:
# 1) TWARDY LIMIT MAX 1 🔴 W PARZE #1+#2 (USUNIĘCIE WYJĄTKU SUPER-LIDERA Z #1/#2)
# 2) PODNIESIENIE ŚWIEŻEJ GORĄCEJ FALI (68–79%) Z 13.5 NA 16.5 PKT
# 3) NOWY DOMYŚLNY TRYB "🎯 AUTO KRÓTKIE OKNA (5–8)" + DYNAMICZNY GENERATOR TOP 3 / TOP 4 / TOP 5
# 4) SYMULATOR V39 NA CAŁEJ BAZIE: PORÓWNANIE STAŁE OKNO 7 vs AUTO KRÓTKIE (5–8) BEZ PODGLĄDANIA PRZYSZŁOŚCI
# =====================================================================
from collections import defaultdict, Counter
from itertools import combinations
from datetime import datetime, timedelta

def render_prediction_algorithm(df_full, default_window=7, default_blue_win=7, default_backtest=40):
    st.divider()

    all_windows = [5, 6, 7, 8, 9, 10, 12, 15]
    short_windows = [5, 6, 7, 8]
    eval_long = 30
    eval_short = 10
    max_table_bt = 40

    if len(df_full) < 85:
        st.warning(f"Za mało danych w bazie ({len(df_full)}), aby uruchomić moduł V39 (wymagane min. 85 losowań).")
        return

    all_lists = df_full["numbers_list"].tolist()
    all_sets = df_full["numbers_set"].tolist()
    all_ids = df_full["draw_id"].tolist()
    all_times = df_full["draw_time"].tolist()
    total_draws = len(df_full)
    latest_idx = total_draws - 1

    last_draw_id = int(all_ids[latest_idx])
    target_draw_id = last_draw_id + 1
    last_time_str = str(all_times[latest_idx]).strip()
    try:
        t_obj = datetime.strptime(last_time_str[-5:], "%H:%M")
        target_time_str = (t_obj + timedelta(minutes=4)).strftime("%H:%M")
    except Exception:
        target_time_str = "T+1 (za 4 min)"

    repeats_series = [len(all_sets[i].intersection(all_sets[i + 1])) for i in range(total_draws - 1)]
    avg_global_rep = sum(repeats_series) / max(1, len(repeats_series))

    st.header(f"🧠 Algorytm V39 — Auto Krótkie (5–8) + Naprawiona Mieszana Para na #{target_draw_id} (godz. {target_time_str})")

    # =================================================================
    # PRZEŁĄCZNIKI GŁÓWNE
    # =================================================================
    mode_map = {
        "🔄 Hybryda (Tabela 1 + Niebieska 🟦)": "hybrid",
        "⬜ Bez Tabeli Niebieskiej (Tabela 1 + Kule)": "no_blue",
    }
    pair_filter_map = {
        "🛡️ Mieszana Para (2 strefy, max 1 🔴)": "mixed_div",
        "📋 Surowy Ranking (bez filtrów)": "raw",
        "🟢 Czyste Świeże w Parze (2 strefy, bez 🔴)": "fresh_pair",
    }
    leader_mode_map = {
        "🎯 Auto Krótkie Okna (5–8)": "auto_short",
        "📌 Stałe Okno 7 (Lider bazy)": "pin_7",
        "🔄 Auto Lider (Wszystkie 5–15)": "auto_all",
    }

    c_m1, c_m2, c_m3 = st.columns([0.95, 1.20, 1.05])
    with c_m1:
        selected_mode_label = st.radio(
            "🎛️ Tryb silnika:",
            options=list(mode_map.keys()),
            index=0, horizontal=True, key="v39_engine_mode_radio"
        )
    with c_m2:
        selected_pf_label = st.radio(
            "🎯 Dobór Pary #1+#2:",
            options=list(pair_filter_map.keys()),
            index=0, horizontal=True, key="v39_pair_filter_radio"
        )
    with c_m3:
        selected_leader_label = st.radio(
            "🏆 Wybór aktywnego okna:",
            options=list(leader_mode_map.keys()),
            index=0, horizontal=True, key="v39_leader_mode_radio"
        )

    active_mode = mode_map[selected_mode_label]
    active_pf = pair_filter_map[selected_pf_label]
    leader_mode = leader_mode_map[selected_leader_label]
    is_no_blue = (active_mode == "no_blue")
    pf_short = "🛡️ MIESZANA" if active_pf == "mixed_div" else ("📋 SUROWY" if active_pf == "raw" else "🟢 ŚWIEŻA PARA")
    mode_tag = ("⬜ BEZ NIEB." if is_no_blue else "🔄 HYBRYDA") + f" | {pf_short}"

    curr_cfg_sig = f"{active_mode}|{active_pf}"
    if st.session_state.get("v39_last_sig") != curr_cfg_sig:
        for k_del in [
            "v39_freq_msg", "v39_freq_df", "v39_t1_msg", "v39_t1_df",
            "v39_t2_msg", "v39_t2_df", "v39_gap_msg", "v39_gap_df",
            "v39_xray_df", "v39_xray_details"
        ]:
            st.session_state.pop(k_del, None)
        st.session_state["v39_last_sig"] = curr_cfg_sig

    def get_zone(pos_nr):
        if pos_nr <= 7:
            return 0
        elif pos_nr <= 14:
            return 1
        return 2

    def zone_badge(z_idx):
        return "🔵 Niska" if z_idx == 0 else ("🟡 Środek" if z_idx == 1 else "🟠 Wysoka")

    # =================================================================
    # SELEKCJA V39: TWARDY LIMIT MAX 1 🔴 W PARZE #1+#2 (IMMUNITET TYLKO NA #3–#5!)
    # =================================================================
    def apply_selection_v39(sorted_cands, pair_mode="mixed_div"):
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
            # Twarde 🟢 Świeże na #1 i #2 (bez łamania reguły przez Super-Lidera!)
            idx1 = pick_first(lambda c: not c["in_p1"])
            if idx1 is None: idx1 = 0
            c1 = sorted_cands[idx1]
            selected.append(c1); used_idx.add(idx1); zone_cnt[c1["zone"]] += 1
            if c1["in_p1"]: red_cnt += 1

            idx2 = pick_first(lambda c: (not c["in_p1"]) and c["zone"] != c1["zone"])
            if idx2 is None: idx2 = pick_first(lambda c: not c["in_p1"])
            if idx2 is None: idx2 = pick_first(lambda c: True)
            c2 = sorted_cands[idx2]
            selected.append(c2); used_idx.add(idx2); zone_cnt[c2["zone"]] += 1
            if c2["in_p1"]: red_cnt += 1
            max_reds_top5 = 1
        else:
            # Twardy limit MAX 1 🔴 w Parze #1+#2 oraz 2 różne strefy!
            idx1 = 0
            c1 = sorted_cands[idx1]
            selected.append(c1); used_idx.add(idx1); zone_cnt[c1["zone"]] += 1
            if c1["in_p1"]: red_cnt += 1

            idx2 = pick_first(lambda c: c["zone"] != c1["zone"] and (red_cnt == 0 or not c["in_p1"]))
            if idx2 is None: idx2 = pick_first(lambda c: red_cnt == 0 or not c["in_p1"])
            if idx2 is None: idx2 = pick_first(lambda c: c["zone"] != c1["zone"])
            if idx2 is None: idx2 = pick_first(lambda c: True)
            c2 = sorted_cands[idx2]
            selected.append(c2); used_idx.add(idx2); zone_cnt[c2["zone"]] += 1
            if c2["in_p1"]: red_cnt += 1
            max_reds_top5 = 2

        # Miejsca #3–#5: preferencja 3. strefy + immunitet Super-Lidera tylko tutaj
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
        if c3["in_p1"]: red_cnt += 1

        while len(selected) < 5:
            idx_n = pick_first(lambda c: zone_cnt[c["zone"]] < 2 and (red_cnt < max_reds_top5 or not c["in_p1"] or c["is_super_leader"]))
            if idx_n is None: idx_n = pick_first(lambda c: zone_cnt[c["zone"]] < 2)
            if idx_n is None: idx_n = pick_first(lambda c: True)
            cn = sorted_cands[idx_n]
            selected.append(cn); used_idx.add(idx_n); zone_cnt[cn["zone"]] += 1
            if cn["in_p1"]: red_cnt += 1

        for idx, c in enumerate(sorted_cands):
            if idx not in used_idx:
                selected.append(c)

        return [dict(item, Rank=f"#{i + 1}") for i, item in enumerate(selected)]

    # =================================================================
    # SILNIK V39: ŚWIEŻA GORĄCA FALA 16.5 PKT + ZAWĘŻONY SUPER-LIDER
    # =================================================================
    def build_scorer_v39(w_size, steps_back, engine_mode="hybrid", pair_mode="mixed_div"):
        earliest_needed = max(max(w_size, 15) - 1, total_draws - 1 - steps_back - max(w_size, 15) - 6)
        min_mode_thr = 3 if w_size >= 12 else 2
        use_blue = (engine_mode == "hybrid")
        node_scale = 0.88 if w_size <= 6 else (0.95 if w_size <= 8 else (0.76 if w_size <= 10 else 0.62))
        base_scale = 0.96 if w_size <= 6 else (1.00 if w_size <= 8 else (1.10 if w_size <= 10 else 1.20))
        local_meta = {}

        for t_i in range(earliest_needed, total_draws):
            w_lists = all_lists[t_i - w_size + 1 : t_i + 1]
            w_sets = all_sets[t_i - w_size + 1 : t_i + 1]
            n_trans = max(1, len(w_lists) - 1)
            curr_l = all_lists[t_i]
            next_s = all_sets[t_i + 1] if (t_i + 1 < total_draws) else set()

            w15_lists = all_lists[max(0, t_i - 14) : t_i + 1]
            w15_sets = all_sets[max(0, t_i - 14) : t_i + 1]
            n15_trans = max(1, len(w15_lists) - 1)

            white_hits_w = [0] * 21
            white_hits_15 = [0] * 21
            pos_modes = {}
            all_modes_set = set()
            pos_rank_tmp = []

            for i in range(1, 21):
                p_idx = i - 1
                rw = sum(1 for k in range(n_trans) if w_lists[k][p_idx] in w_sets[k + 1])
                white_hits_w[i] = rw
                white_hits_15[i] = sum(1 for k in range(n15_trans) if w15_lists[k][p_idx] in w15_sets[k + 1])

                cnts = Counter(w_lists[k][p_idx] for k in range(len(w_lists)))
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
                    blue_hit_by_col[m_col] = (b_val in next_s) if (t_i + 1 < total_draws) else False

            local_meta[t_i] = {
                "white_hits_w": white_hits_w,
                "white_hits_15": white_hits_15,
                "n15_trans": n15_trans,
                "pos_modes": pos_modes,
                "all_modes_set": all_modes_set,
                "blue_col_for_pos": blue_col_for_pos,
                "blue_hit_by_col": blue_hit_by_col
            }

        score_cache = {}

        def score_at_t(t_idx, return_df=False):
            if t_idx in score_cache and not return_df:
                return score_cache[t_idx]

            w_lists = all_lists[t_idx - w_size + 1 : t_idx + 1]
            w_sets = all_sets[t_idx - w_size + 1 : t_idx + 1]
            trans_count = max(1, len(w_lists) - 1)
            curr_nums = all_lists[t_idx]

            prev1_set = all_sets[t_idx - 1] if t_idx >= 1 else set()
            prev2_set = all_sets[t_idx - 2] if t_idx >= 2 else set()
            prev3_set = all_sets[t_idx - 3] if t_idx >= 3 else set()

            meta_now = local_meta[t_idx]
            white_w_now = meta_now["white_hits_w"]
            white_15_now = meta_now["white_hits_15"]
            n15_trans_now = meta_now["n15_trans"]
            pos_modes_now = meta_now["pos_modes"]
            all_modes_set_now = meta_now["all_modes_set"]
            blue_col_map = meta_now["blue_col_for_pos"]
            max_w_curr = max(white_w_now[1:]) if total_draws > 1 else 3
            max_w15 = max(white_15_now[1:]) if total_draws > 1 else 5

            sq1 = [False] * 21
            sq2 = [False] * 21
            sq3 = [False] * 21
            if t_idx >= 1:
                s0, l1 = all_sets[t_idx], all_lists[t_idx - 1]
                for p in range(20):
                    if l1[p] in s0: sq1[p + 1] = True
            if t_idx >= 2:
                s1, l2 = all_sets[t_idx - 1], all_lists[t_idx - 2]
                for p in range(20):
                    if l2[p] in s1: sq2[p + 1] = True
            if t_idx >= 3:
                s2, l3 = all_sets[t_idx - 2], all_lists[t_idx - 3]
                for p in range(20):
                    if l3[p] in s2: sq3[p + 1] = True

            blue_hits = [0] * 21
            blue_r2 = [0] * 21
            blue_steps = 0
            prev1_blue = {}
            prev2_blue = {}
            if use_blue:
                start_b = max(earliest_needed, t_idx - w_size)
                for b_t in range(start_b, t_idx):
                    blue_steps += 1
                    bmap = local_meta[b_t]["blue_hit_by_col"]
                    is_r2 = (b_t >= t_idx - 2)
                    for mc in range(1, 21):
                        if bmap.get(mc, False):
                            blue_hits[mc] += 1
                            if is_r2: blue_r2[mc] += 1
                prev1_blue = local_meta[t_idx - 1]["blue_hit_by_col"] if (t_idx - 1) in local_meta else {}
                prev2_blue = local_meta[t_idx - 2]["blue_hit_by_col"] if (t_idx - 2) in local_meta else {}

            win_ball_freq = [0] * 71
            win_ball_t1_all = [0] * 71
            win_ball_t1_past = [0] * 71
            for k_i, d_l in enumerate(w_lists):
                nxt_ws = w_sets[k_i + 1] if k_i < trans_count else None
                is_past_trans = (k_i < trans_count - 1)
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
                z_id = get_zone(pos_nr)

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
                bt1_all = win_ball_t1_all[ball]
                bt1_past = win_ball_t1_past[ball]

                in_p1 = (ball in prev1_set)
                in_p2 = (ball in prev2_set)
                in_p3 = (ball in prev3_set)
                streak_len = 1 + (1 if in_p1 else 0) + (1 if (in_p1 and in_p2) else 0) + (1 if (in_p1 and in_p2 and in_p3) else 0)

                mode_ball, mode_cnt = pos_modes_now[pos_nr]
                is_exact_mode = (ball == mode_ball and mode_cnt >= min_mode_thr)
                in_modes = (ball in all_modes_set_now)
                mode_str = f"🎯 Lider P{pos_nr:02d} (x{mode_cnt})" if is_exact_mode else ("⭐ W 'Najczęstszej'" if in_modes else "-")

                m_col = blue_col_map.get(pos_nr, 0) if use_blue else 0
                b_cnt = blue_hits[m_col] if use_blue else 0
                b_rate = (b_cnt / denom_b) if use_blue else 0.0
                b_u1 = prev1_blue.get(m_col, False) if use_blue else False
                b_u2 = prev2_blue.get(m_col, False) if use_blue else False

                # POPRAWKA V39: Zawężony Super-Lider (M.01 >= 50% LUB świeża 🟢 z >= 2x bt1_past + ⭐ Najczęstsza)
                is_super_leader = (
                    (use_blue and m_col == 1 and b_rate >= 0.50)
                    or ((not in_p1) and bt1_past >= 2 and (in_modes or is_exact_mode))
                )

                # FILAR 1: BAZA POZYCJI
                if 0.33 <= pw_rate <= 0.65:
                    pts_own_w = 22.0 + (pw_rel * 8.0)
                elif pw_rate > 0.65:
                    pts_own_w = 23.0 + (pw_rel * 3.0)
                else:
                    pts_own_w = (pw_rate / 0.33) * 19.0 + (pw_rel * 3.0)

                pts_w15_anchor = w15_ratio * (11.0 if w_size >= 10 else 9.0)
                pillar_pos = (pts_own_w * base_scale) + pts_w15_anchor

                # FILAR 2: WĘZEŁ + TABELA NIEBIESKA
                if use_blue:
                    if s_d1 and b_u1:
                        pts_node = 15.5; path_str = "⬜+🟦 Podwójny kwadrat w T-1"
                    elif s_d1:
                        pts_node = 13.5; path_str = "⬜ Biały kwadrat w T-1"
                    elif b_u1:
                        pts_node = 11.5; path_str = f"🟦 Niebieski kwadrat M.{m_col:02d}"
                    elif s_d2 and b_u2:
                        pts_node = 9.5; path_str = "⬜+🟦 Aktywna w T-2"
                    elif s_d2 or b_u2:
                        pts_node = 6.5; path_str = "Aktywna w T-2"
                    elif s_adj:
                        pts_node = 3.0; path_str = "⬜ Kwadrat obok"
                    else:
                        pts_node = 0.0; path_str = "Cisza w 2 ost."

                    pts_blue = min(19.0, (b_rate / 0.50) * 16.5 + (2.5 if (m_col <= 6 and b_rate >= 0.30) else 0.0))
                    pillar_node = max(0.0, (pts_node * node_scale) + pts_blue - (3.5 if (s_d1 and s_d2 and s_d3) else 0.0))
                else:
                    if s_d1 and s_d2 and s_d3:
                        pts_node = 13.5; path_str = "⬜⬜⬜ 3x z rzędu (chłodzenie)"
                    elif s_d1 and s_d2:
                        pts_node = 18.0; path_str = "⬜⬜ Seria białych kwadratów"
                    elif s_d1:
                        pts_node = 17.0; path_str = "⬜ Biały kwadrat w T-1"
                    elif s_d2:
                        pts_node = 11.5; path_str = "⬜ Biały kwadrat w T-2"
                    elif s_d3:
                        pts_node = 7.5; path_str = "⬜ Biały kwadrat w T-3"
                    elif s_adj:
                        pts_node = 4.0; path_str = "⬜ Kwadrat obok"
                    else:
                        pts_node = 0.0; path_str = "Brak ⬜ w 3 ost."
                    pillar_node = (pts_node * node_scale) + min(8.0, o_r3 * 2.6)

                # FILAR 3: DYNAMIKA KULI (POPRAWKA V39: ŚWIEŻA GORĄCA FALA 68–79% = 16.5 PKT!)
                is_overheated = (bf_rate >= 0.80)
                is_long_streak = (streak_len >= 4)
                is_hot_wave = (0.67 < bf_rate < 0.80)
                is_golden_wave = (0.28 <= bf_rate <= 0.67) and (bt1_past >= 1 or bf_win >= 2)

                if is_overheated:
                    pts_wave = -5.5; wave_tag = f"🌡️ Przegrzana ({bf_win}/{w_size})"
                elif is_long_streak:
                    pts_wave = 8.5 if is_super_leader else 6.0
                    wave_tag = f"🔴🔥 Seria 4x ({bf_win}/{w_size})"
                elif is_hot_wave and not in_p1:
                    # Podniesienie z 13.5 -> 16.5 pkt: najgorętsze świeże kule (np. 5/7=71%) nie przegrywają z wolniejszymi!
                    pts_wave = 16.5; wave_tag = f"🟢🔥 Świeża Gorąca Fala ({bf_win}/{w_size})"
                elif is_hot_wave and in_p1:
                    pts_wave = 10.5; wave_tag = f"🔴🔥 Gorąca z T-1 ({bf_win}/{w_size})"
                elif is_golden_wave and not in_p1:
                    pts_wave = 16.0; wave_tag = f"🟢🎯 Świeża Złota Fala ({bf_win}/{w_size})"
                elif is_golden_wave and in_p1:
                    pts_wave = 13.0; wave_tag = f"🔴🎯 Fala z T-1 ({bf_win}/{w_size})"
                elif not in_p1 and (s_d1 or pw_rate >= 0.40):
                    pts_wave = 13.5; wave_tag = "🟢 Świeża na mocnej Poz."
                elif in_p1 and (s_d1 or pw_rate >= 0.40):
                    pts_wave = 10.5; wave_tag = "🔴 Powt. na mocnej Poz."
                elif 0.20 <= bf_rate <= 0.67:
                    pts_wave = 9.5 if not in_p1 else 7.5
                    wave_tag = f"⚖️ Stabilna ({bf_win}/{w_size})"
                else:
                    pts_wave = 6.0; wave_tag = f"🌱 Nowa ({bf_win}/{w_size})"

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
                    verdict_str = f"🛡️👑 Super-Lider ({'M.01' if (use_blue and m_col == 1 and b_rate >= 0.50) else f'🟢T+1:{bt1_past}x⭐'})"
                elif is_overheated:
                    verdict_str = f"🌡️ Przegrzana ({bf_win}/{w_size})"
                elif is_long_streak:
                    verdict_str = f"🔴🔥 Seria 4x ({bf_win}/{w_size})"
                elif is_hot_wave and not in_p1:
                    verdict_str = f"🟢🔥 Świeża Gorąca ({bf_win}/{w_size})"
                elif is_hot_wave:
                    verdict_str = f"🔥 Gorąca Fala ({bf_win}/{w_size})"
                elif is_golden_wave and (s_d1 or (use_blue and b_u1)):
                    verdict_str = f"💎 Złota Fala + Kwadrat P{pos_nr:02d}"
                elif use_blue and b_rate >= 0.40:
                    verdict_str = f"🟦👑 Lider M.{m_col:02d} ({b_cnt}/{blue_steps})"
                elif s_d1:
                    verdict_str = f"⬜ Żywy Kwadrat P{pos_nr:02d}"
                elif pw_rate >= 0.40:
                    verdict_str = f"🏆 Liderka Okna {w_size} ({pw_hits}/{trans_count})"
                elif cold_adj <= -6.5:
                    verdict_str = f"❄️ Uśpiona P{pos_nr:02d}"
                else:
                    verdict_str = wave_tag

                pos_label = f"Poz. {pos_nr:02d}" if not use_blue else f"Poz. {pos_nr:02d} (🟦 M.{m_col:02d})"
                raw_candidates.append({
                    "pos_nr": pos_nr, "zone": z_id, "in_p1": in_p1, "blue_m": m_col,
                    "w15_hits": w15_h, "pw_pct": round(pw_rate * 100.0, 1), "b_pct": round(b_rate * 100.0, 1),
                    "is_overheated": 1 if is_overheated else 0, "bt1_past": bt1_past,
                    "is_super_leader": is_super_leader,
                    "Pozycja": pos_label, "Strefa": zone_badge(z_id), "Liczba": ball,
                    "Typ": "🔴 z T-1" if in_p1 else "🟢 Świeża",
                    "Score": final_score, "Status V39": verdict_str,
                    "⬜ Własne (okno i 15)": f"{pw_hits}/{trans_count} ({pw_rate*100:.0f}%) | 15: {w15_h}/{n15_trans_now}",
                    "🟦 Kolumna M": f"M.{m_col:02d}: {b_cnt}/{blue_steps} ({b_rate*100:.0f}%)" if use_blue else "-",
                    "Węzeł": path_str,
                    "Fala Kuli": f"{bf_win}/{w_size} ({bf_rate*100:.0f}%) | T+1: {bt1_all}x",
                    "⭐ Najczęstsza": mode_str
                })

            raw_candidates.sort(key=lambda x: (-x["Score"], x["is_overheated"], x["in_p1"], -x["pw_pct"], -x["b_pct"]))
            raw_top2_balls = (int(raw_candidates[0]["Liczba"]), int(raw_candidates[1]["Liczba"]))
            final_cands = apply_selection_v39(raw_candidates, pair_mode=pair_mode)

            res = (final_cands, raw_top2_balls, win_ball_freq, win_ball_t1_all, all_modes_set_now)
            score_cache[t_idx] = res

            if return_df:
                df_c = pd.DataFrame(final_cands)
                cols = ["Rank"] + [c for c in df_c.columns if c != "Rank"]
                return df_c[cols], win_ball_freq, win_ball_t1_all, all_modes_set_now
            return res

        return score_at_t

    def get_echo_candidates_at_t(scorer_fn, t_idx):
        prev_cands, _, _, _, _ = scorer_fn(t_idx - 1, return_df=False)
        actual_at_t = all_sets[t_idx]
        missed_pair = [c for c in prev_cands[:2] if c["Liczba"] not in actual_at_t]
        missed_rest = [c for c in prev_cands[2:5] if c["Liczba"] not in actual_at_t]
        return missed_pair, missed_rest

    def calc_rolling_power(ph_oldest_to_newest, t5_2p_oldest_to_newest):
        n_w = max(1, len(ph_oldest_to_newest))
        p_any_30 = sum(1 for x in ph_oldest_to_newest if x >= 1)
        p_both_30 = sum(1 for x in ph_oldest_to_newest if x == 2)
        rec10 = ph_oldest_to_newest[-eval_short:]
        p_any_10 = sum(1 for x in rec10 if x >= 1)
        p_both_10 = sum(1 for x in rec10 if x == 2)
        p_rec5 = sum(1 for x in ph_oldest_to_newest[-5:] if x >= 1)
        t5_2p_30 = sum(t5_2p_oldest_to_newest)
        ball_pct_30 = ((p_any_30 + p_both_30) / (n_w * 2.0)) * 100.0
        ball_pct_10 = ((p_any_10 + p_both_10) / (max(1, len(rec10)) * 2.0)) * 100.0
        return (
            (ball_pct_30 * 2.4)
            + (p_both_30 * 3.2)
            + ((p_any_30 / n_w) * 28.0)
            + ((t5_2p_30 / n_w) * 14.0)
            + (ball_pct_10 * 0.35)
            + (p_rec5 * 0.8)
        )

    def analyze_boolean_gaps(flags):
        n = len(flags)
        hit_indices = [i for i, f in enumerate(flags) if f]
        runs = []
        cur_start = None
        for i, f in enumerate(flags):
            if not f:
                if cur_start is None:
                    cur_start = i
            else:
                if cur_start is not None:
                    runs.append((i - cur_start, cur_start, i - 1))
                    cur_start = None
        if cur_start is not None:
            runs.append((n - cur_start, cur_start, n - 1))

        if runs:
            max_gap, max_start, max_end = max(runs, key=lambda x: (x[0], x[2]))
        else:
            max_gap, max_start, max_end = 0, None, None

        if len(hit_indices) >= 2:
            gaps_between = [hit_indices[j] - hit_indices[j - 1] - 1 for j in range(1, len(hit_indices))]
            avg_gap = sum(gaps_between) / len(gaps_between)
            avg_cycle = n / len(hit_indices)
            sg = sorted(gaps_between)
            mid = len(sg) // 2
            med_gap = sg[mid] if len(sg) % 2 == 1 else (sg[mid - 1] + sg[mid]) / 2.0
            back_to_back = sum(1 for g in gaps_between if g == 0)
            curr_gap = (n - 1) - hit_indices[-1]
        elif len(hit_indices) == 1:
            avg_gap = float(max_gap)
            avg_cycle = float(n)
            med_gap = float(max_gap)
            back_to_back = 0
            curr_gap = (n - 1) - hit_indices[0]
        else:
            avg_gap = float(n)
            avg_cycle = float(n)
            med_gap = float(n)
            back_to_back = 0
            curr_gap = n

        return {
            "hits": len(hit_indices), "avg_gap": avg_gap, "avg_cycle": avg_cycle,
            "max_gap": max_gap, "max_start": max_start, "max_end": max_end,
            "med_gap": med_gap, "curr_gap": curr_gap, "back_to_back": back_to_back
        }

    # Dynamiczny generator systemów 2/2 dla AKTYWNEGO okna (+ rezerwowe krótkie okno do koszyka)
    def build_freq_systems_for_window(main_sc, alt_sc, t_idx):
        c_main, _, _, _, _ = main_sc(t_idx, return_df=False)
        c_alt, _, _, _, _ = alt_sc(t_idx, return_df=False)

        bm = [int(c_main[k]["Liczba"]) for k in range(5)]
        pm = tuple(sorted((bm[0], bm[1])))
        pa = tuple(sorted((int(c_alt[0]["Liczba"]), int(c_alt[1]["Liczba"]))))

        return {
            "main_1p": ([pm], bm[:2]),
            "main_top3": ([tuple(sorted(pr)) for pr in combinations(bm[:3], 2)], bm[:3]),
            "main_top4": ([tuple(sorted(pr)) for pr in combinations(bm[:4], 2)], bm[:4]),
            "main_top5": ([tuple(sorted(pr)) for pr in combinations(bm[:5], 2)], bm[:5]),
            "basket_2": (list(dict.fromkeys([pm, pa])), None),
            "pm": pm, "pa": pa
        }

    def eval_v39_with_gaps(w_sz, e_mode, p_mode, n_eval, with_echo=False, collect_trace=False):
        sc = build_scorer_v39(w_sz, n_eval + 6, engine_mode=e_mode, pair_mode=p_mode)
        p_any = p_both = t5_hits = t5_2p = s1_h = s2_h = s3_h = z0_5 = 0
        mix_any = mix_both = echo_tot = echo_hits = 0

        flags_2z2, flags_any, flags_t5_2p = [], [], []
        trace_recs = [] if collect_trace else None

        start_t = latest_idx - n_eval
        for chron_i in range(n_eval):
            t_c = start_t + chron_i
            cands, raw_t2, _, _, _ = sc(t_c, return_df=False)
            nxt = all_sets[t_c + 1]
            t5_balls = [int(cands[k]["Liczba"]) for k in range(5)]
            hf = [b in nxt for b in t5_balls]
            hc = sum(1 for x in hf if x)

            is_any = hf[0] or hf[1]
            is_2z2 = hf[0] and hf[1]
            is_t5_2p = (hc >= 2)
            flags_any.append(is_any); flags_2z2.append(is_2z2); flags_t5_2p.append(is_t5_2p)

            t5_hits += hc
            if hc == 0: z0_5 += 1
            if is_t5_2p: t5_2p += 1
            if hf[0]: s1_h += 1
            if hf[1]: s2_h += 1
            if hf[2]: s3_h += 1
            if is_any: p_any += 1
            if is_2z2: p_both += 1

            if collect_trace:
                raw_2z2 = (raw_t2[0] in nxt) and (raw_t2[1] in nxt)
                esc_to_3 = (not is_2z2) and ((hf[0] and hf[2]) or (hf[1] and hf[2]))
                trace_recs.append({
                    "t_c": t_c, "t5_balls": t5_balls, "hf": hf, "hc": hc,
                    "is_any": is_any, "is_2z2": is_2z2, "raw_t2": raw_t2,
                    "raw_2z2": raw_2z2, "esc_to_3": esc_to_3, "rep_cnt": repeats_series[t_c]
                })

            if with_echo:
                mp, mr = get_echo_candidates_at_t(sc, t_c)
                for cm in mp:
                    echo_tot += 1
                    if cm["Liczba"] in nxt: echo_hits += 1
                all_m = mp + mr
                e1 = all_m[0]["Liczba"] if all_m else cands[1]["Liczba"]
                m1, m2 = (cands[0]["Liczba"] in nxt), (e1 in nxt)
                if m1 or m2: mix_any += 1
                if m1 and m2: mix_both += 1

        g_2z2 = analyze_boolean_gaps(flags_2z2)
        g_any = analyze_boolean_gaps(flags_any)
        g_t5 = analyze_boolean_gaps(flags_t5_2p)

        return {
            "p_any": p_any, "p_both": p_both, "t5_hits": t5_hits, "t5_2p": t5_2p,
            "s1_h": s1_h, "s2_h": s2_h, "s3_h": s3_h, "z0_5": z0_5,
            "mix_any": mix_any, "mix_both": mix_both, "echo_tot": echo_tot, "echo_hits": echo_hits,
            "g_2z2": g_2z2, "g_any": g_any, "g_t5": g_t5,
            "avg_gap": g_2z2["avg_gap"], "avg_cycle": g_2z2["avg_cycle"],
            "max_gap": g_2z2["max_gap"], "med_gap": g_2z2["med_gap"],
            "curr_gap": g_2z2["curr_gap"], "back_to_back": g_2z2["back_to_back"],
            "flags_2z2": flags_2z2, "trace": trace_recs
        }

    # =================================================================
    # ⚡ MODUŁ 1: SYMULATOR V39 — STAŁE OKNO 7 vs AUTO KRÓTKIE (5–8) NA CAŁEJ BAZIE!
    # =================================================================
    ab_max = max(30, total_draws - 65)
    with st.expander(f"⚡ SYMULATOR V39 (CAŁA BAZA {ab_max} gier): Stałe Okno 7 vs 🎯 Auto Krótkie (5–8) — 1 Para, TOP 3, TOP 4, TOP 5!", expanded=True):
        st.caption(
            f"Uczciwy test kroczący (bez podglądania przyszłości) na wszystkich **{ab_max}** losowaniach (**{mode_tag}**): "
            "sprawdza, czy **🎯 Auto Krótkie (5–8)** przebija **📌 Stałe Okno 7** w częstości `2/2`, MAX przerwie i jakości na 100 zagranych par."
        )
        run_freq_btn = st.button(
            f"⚡ Porównaj Stałe Okno 7 vs Auto Krótkie (5–8) na całej bazie ({ab_max} gier)",
            type="primary",
            use_container_width=True,
            key="v39_btn_freq_sim"
        )

        if run_freq_btn:
            prog_f = st.progress(0, text=f"Buduję silniki dla krótkich okien (5–8) na {ab_max} grach...")
            short_sim_scorers = {}
            for i_w, wv in enumerate(short_windows):
                short_sim_scorers[wv] = build_scorer_v39(wv, ab_max + eval_long + 8, engine_mode=active_mode, pair_mode=active_pf)
                prog_f.progress(0.08 * (i_w + 1))

            start_t = latest_idx - ab_max
            base_t = start_t - eval_long
            hist_len = ab_max + eval_long

            # Prekalkulacja kroczącej historii wyników (ph i t5_2p) dla okien 5, 6, 7, 8
            hist_ph = {w: [0] * hist_len for w in short_windows}
            hist_t5 = {w: [0] * hist_len for w in short_windows}
            hist_b5 = {w: [None] * hist_len for w in short_windows}

            for i_w, wv in enumerate(short_windows):
                sc_w = short_sim_scorers[wv]
                for idx_h in range(hist_len):
                    t_c = base_t + idx_h
                    cands_c, _, _, _, _ = sc_w(t_c, return_df=False)
                    b5 = [int(cands_c[k]["Liczba"]) for k in range(5)]
                    hist_b5[wv][idx_h] = b5
                    nxt = all_sets[t_c + 1]
                    ph = (1 if b5[0] in nxt else 0) + (1 if b5[1] in nxt else 0)
                    hc = sum(1 for b in b5 if b in nxt)
                    hist_ph[wv][idx_h] = ph
                    hist_t5[wv][idx_h] = 1 if hc >= 2 else 0
                prog_f.progress(0.32 + 0.12 * (i_w + 1))

            sys_defs = [
                ("o7_1p", "📌 Okno 7: 1 Para (#1 + #2)"),
                ("auto_1p", "🎯 Auto Krótkie (5–8): 1 Para (#1 + #2)"),
                ("o7_top3", "📌 Okno 7: System TOP 3 (3 pary)"),
                ("auto_top3", "🎯 Auto Krótkie (5–8): System TOP 3 (3 pary)"),
                ("o7_top4", "📌 Okno 7: System TOP 4 (6 par)"),
                ("auto_top4", "🎯 Auto Krótkie (5–8): System TOP 4 (6 par)"),
                ("o7_top5", "🚀 Okno 7: System TOP 5 (10 par)"),
            ]
            s_flags = {k: [] for k, _ in sys_defs}
            s_pairs_tot = {k: 0 for k, _ in sys_defs}
            s_pair_wins = {k: 0 for k, _ in sys_defs}
            s_multi_win_games = {k: 0 for k, _ in sys_defs}

            for ci in range(ab_max):
                idx_h = eval_long + ci
                t_c = start_t + ci
                nxt = all_sets[t_c + 1]

                # Wybór lidera 5–8 wyłącznie na podstawie 30 POPRZEDNICH zakończonych gier [idx_h - 30 : idx_h]
                best_sw = max(
                    short_windows,
                    key=lambda w: calc_rolling_power(
                        hist_ph[w][idx_h - eval_long : idx_h],
                        hist_t5[w][idx_h - eval_long : idx_h]
                    )
                )

                b7 = hist_b5[7][idx_h]
                ba = hist_b5[best_sw][idx_h]

                pair_sets = {
                    "o7_1p": [tuple(sorted((b7[0], b7[1])))],
                    "auto_1p": [tuple(sorted((ba[0], ba[1])))],
                    "o7_top3": [tuple(sorted(pr)) for pr in combinations(b7[:3], 2)],
                    "auto_top3": [tuple(sorted(pr)) for pr in combinations(ba[:3], 2)],
                    "o7_top4": [tuple(sorted(pr)) for pr in combinations(b7[:4], 2)],
                    "auto_top4": [tuple(sorted(pr)) for pr in combinations(ba[:4], 2)],
                    "o7_top5": [tuple(sorted(pr)) for pr in combinations(b7[:5], 2)],
                }

                for sk, _ in sys_defs:
                    plist = pair_sets[sk]
                    s_pairs_tot[sk] += len(plist)
                    wh = sum(1 for a, b in plist if (a in nxt and b in nxt))
                    s_pair_wins[sk] += wh
                    s_flags[sk].append(wh >= 1)
                    if wh >= 3:
                        s_multi_win_games[sk] += 1

                if ci % 200 == 0:
                    prog_f.progress(min(0.99, 0.80 + 0.19 * (ci / ab_max)))

            prog_f.progress(1.0)
            prog_f.empty()

            freq_rows = []
            for sk, s_lbl in sys_defs:
                g = analyze_boolean_gaps(s_flags[sk])
                avg_cost = s_pairs_tot[sk] / ab_max
                eff_100 = (s_pair_wins[sk] / max(1, s_pairs_tot[sk])) * 100.0
                avg_wins_in_hit = (s_pair_wins[sk] / max(1, g["hits"]))
                freq_rows.append({
                    f"System ({mode_tag})": s_lbl,
                    "raw_max": g["max_gap"], "raw_eff": eff_100,
                    "Gry z 2/2 (%)": f"{g['hits']}x ({g['hits']/ab_max*100:.1f}%)",
                    "Śr. odstęp / Med.": f"{g['avg_gap']:.1f}g / {g['med_gap']:.0f}g",
                    "MAX bez 2/2": f"{g['max_gap']} gier",
                    "Teraz bez 2/2": f"{g['curr_gap']}g",
                    "Koszt (par/grę)": f"{avg_cost:.0f} par",
                    "Wygr. par w trafnej grze": f"śr. {avg_wins_in_hit:.2f} (3+ par: {s_multi_win_games[sk]}x)",
                    "Jakość / 100 par": f"{eff_100:.2f}% ({s_pair_wins[sk]}/{s_pairs_tot[sk]})"
                })

            best_eff = max(freq_rows, key=lambda r: r["raw_eff"])
            freq_rows.append({
                f"System ({mode_tag})": "🎲 Teoria Keno (1p / 3p / 6p / 10p)",
                "raw_max": 999, "raw_eff": 7.87,
                "Gry z 2/2 (%)": "7.9% / 19.4% / 32.1% / 44.4%",
                "Śr. odstęp / Med.": "11.7g / 4.1g / 2.1g / 1.3g",
                "MAX bez 2/2": "~65g / ~23g / ~14g / ~11g",
                "Teraz bez 2/2": "-",
                "Koszt (par/grę)": "1 / 3 / 6 / 10",
                "Wygr. par w trafnej grze": "1.0 / 1.2 / 1.5 / 1.8",
                "Jakość / 100 par": "7.87% (baza losowa)"
            })

            st.session_state["v39_freq_df"] = pd.DataFrame(freq_rows).drop(columns=["raw_max", "raw_eff"])
            st.session_state["v39_freq_msg"] = (
                f"⚡ **WYNIK SYMULATORA V39 ({ab_max} gier):** "
                f"Najwyższa jakość na 100 zagranych par: **{best_eff[f'System ({mode_tag})']}** "
                f"(**{best_eff['Jakość / 100 par']}** vs losowe `7.87%` | Gry z `2/2`: **{best_eff['Gry z 2/2 (%)']}** | MAX przerwa: **{best_eff['MAX bez 2/2']}**)."
            )

        if "v39_freq_msg" in st.session_state:
            st.success(st.session_state["v39_freq_msg"])
        if "v39_freq_df" in st.session_state:
            st.dataframe(st.session_state["v39_freq_df"], hide_index=True, use_container_width=True)

    # =================================================================
    # 🩻 MODUŁ 2: PEŁNE ODSTĘPY + RENTGEN NAJDŁUŻSZEJ PRZERWY (WSZYSTKIE 8 OKIEN)
    # =================================================================
    with st.expander(f"🩻 PEŁNE ODSTĘPY & RENTGEN NAJDŁUŻSZEJ PRZERWY — Wszystkie 8 Zakresów (5–15) na bazie {ab_max} gier", expanded=False):
        run_gaps_btn = st.button(
            f"🩻 Uruchom Pełne Odstępy + Rentgen Najdłuższych Przerw (Wszystkie 8 Zakresów | {ab_max} gier)",
            use_container_width=True,
            key="v39_btn_gaps_xray"
        )

        if run_gaps_btn:
            prog_g = st.progress(0, text=f"Liczę pełne odstępy i Rentgen V39 dla 8 okien ({ab_max} gier)...")
            all_evals = {}
            for idx_w, w_val in enumerate(all_windows):
                all_evals[w_val] = eval_v39_with_gaps(w_val, active_mode, active_pf, ab_max, with_echo=False, collect_trace=True)
                prog_g.progress((idx_w + 1) / len(all_windows))
            prog_g.empty()

            gap_rows = []
            for w_val in all_windows:
                d = all_evals[w_val]
                g2, g1, g5 = d["g_2z2"], d["g_any"], d["g_t5"]
                pb_pct = ((d["p_any"] + d["p_both"]) / (ab_max * 2.0)) * 100.0
                gap_rows.append({
                    f"Zakres ({mode_tag})": f"Okno {w_val}",
                    "raw_both": d["p_both"], "raw_max2": g2["max_gap"], "raw_avg2": g2["avg_gap"],
                    "Pełne 2/2 (%)": f"{d['p_both']}x ({d['p_both']/ab_max*100:.2f}%)",
                    "2/2: Śr. / Med. / MAX": f"{g2['avg_gap']:.1f}g / {g2['med_gap']:.0f}g / MAX {g2['max_gap']}g",
                    "2/2 teraz": f"{g2['curr_gap']}g",
                    "Min. 1 z pary: Śr. / MAX": f"{g1['avg_gap']:.1f}g / MAX {g1['max_gap']}g (teraz {g1['curr_gap']}g)",
                    "TOP 5 (2+): Śr. / MAX": f"{g5['avg_gap']:.1f}g / MAX {g5['max_gap']}g (teraz {g5['curr_gap']}g)",
                    "Para #1+#2 /kulę": f"{pb_pct:.2f}%"
                })

            best_both_row = max(gap_rows, key=lambda r: (r["raw_both"], -r["raw_max2"]))
            best_safe_row = min(gap_rows, key=lambda r: (r["raw_max2"], r["raw_avg2"]))

            gap_rows.append({
                f"Zakres ({mode_tag})": "🎲 Teoria losowa Keno (20/70)",
                "raw_both": 0, "raw_max2": 999, "raw_avg2": 999,
                "Pełne 2/2 (%)": f"~{ab_max*0.0787:.0f}x (7.87%)",
                "2/2: Śr. / Med. / MAX": "11.7g / 8g / ~60–75g",
                "2/2 teraz": "-",
                "Min. 1 z pary: Śr. / MAX": "1.0g / ~9–11g",
                "TOP 5 (2+): Śr. / MAX": "1.3g / ~10–13g",
                "Para #1+#2 /kulę": "28.57%"
            })

            xray_rows = []
            xray_details_by_win = {}
            short_win_set = {5, 6, 7, 8}

            for w_val in all_windows:
                d = all_evals[w_val]
                g2, tr = d["g_2z2"], d["trace"]
                ms, me = g2["max_start"], g2["max_end"]
                if ms is None or me is None or g2["max_gap"] == 0:
                    continue

                d_len = me - ms + 1
                sub_tr = tr[ms : me + 1]
                start_draw_num = int(all_ids[sub_tr[0]["t_c"] + 1])
                end_draw_num = int(all_ids[sub_tr[-1]["t_c"] + 1])
                drought_avg_rep = sum(r["rep_cnt"] for r in sub_tr) / d_len
                rep_diff = drought_avg_rep - avg_global_rep
                cnt_1z2 = sum(1 for r in sub_tr if r["is_any"])
                cnt_0z5 = sum(1 for r in sub_tr if r["hc"] == 0)
                cnt_2p5 = sum(1 for r in sub_tr if r["hc"] >= 2)
                cnt_esc3 = sum(1 for r in sub_tr if r["esc_to_3"])
                cnt_raw_2z2 = sum(1 for r in sub_tr if r["raw_2z2"])

                other_counts = {ow: sum(1 for ci in range(ms, me + 1) if all_evals[ow]["flags_2z2"][ci]) for ow in all_windows if ow != w_val}
                best_ow = max(other_counts.items(), key=lambda x: x[1])
                short_others_sum = sum(v for k, v in other_counts.items() if k in short_win_set)
                any_other_games = sum(1 for ci in range(ms, me + 1) if any(all_evals[ow]["flags_2z2"][ci] for ow in all_windows if ow != w_val))

                causes = []
                if drought_avg_rep <= avg_global_rep - 0.35: causes.append("📉 Susza powtórek w Keno")
                if cnt_raw_2z2 >= 2 and active_pf != "raw": causes.append(f"🛡️ Filtr rozbił {cnt_raw_2z2}x 2/2")
                if cnt_esc3 >= max(3, int(d_len * 0.08)): causes.append(f"➡️ {cnt_esc3}x uciekło na Typ #3")
                if not causes: causes.append("🎲 Naturalna wariancja 2/2")

                xray_rows.append({
                    "Okno": f"Okno {w_val}",
                    "MAX przerwa 2/2": f"{d_len} gier",
                    "Zakres losowań (T+1)": f"#{start_draw_num} ➔ #{end_draw_num}",
                    "Śr. powtórek Keno": f"{drought_avg_rep:.2f} ({rep_diff:+.2f})",
                    "Trafienia 1/2 w suszy": f"{cnt_1z2}/{d_len} ({cnt_1z2/d_len*100:.0f}%)",
                    "TOP 5: 2+/5 | 0/5": f"2+: {cnt_2p5}x | 0/5: {cnt_0z5}x",
                    "Uciekło na #3 (1+3/2+3)": f"{cnt_esc3}x",
                    "Surowy miał 2/2": f"{cnt_raw_2z2}x" if active_pf != "raw" else "— (tryb Surowy)",
                    "Inne okna trafiły 2/2": f"Lider O.{best_ow[0]}: {best_ow[1]}x | W {any_other_games} grach (krótkie: {short_others_sum}x)",
                    "Główny wniosek": " | ".join(causes)
                })

                det_rows = []
                for offset_i, r in enumerate(sub_tr):
                    ci = ms + offset_i
                    tc = r["t_c"]
                    t5b, hf = r["t5_balls"], r["hf"]
                    other_hit_wins = [f"O.{ow}" for ow in all_windows if ow != w_val and all_evals[ow]["flags_2z2"][ci]]
                    det_rows.append({
                        "Lp": offset_i + 1,
                        "Losowanie (T+1)": f"#{all_ids[tc + 1]} ({all_times[tc + 1]})",
                        "Powt. Keno": r["rep_cnt"],
                        "Para #1+#2": f"{t5b[0]:02d}{'🟩' if hf[0] else ''} + {t5b[1]:02d}{'🟩' if hf[1] else ''}",
                        "Typ #3 / #4 / #5": f"{t5b[2]:02d}{'🟩' if hf[2] else ''} | {t5b[3]:02d}{'🟩' if hf[3] else ''} | {t5b[4]:02d}{'🟩' if hf[4] else ''}",
                        "TOP 5": f"{r['hc']}/5",
                        "Surowy #1+#2": f"{r['raw_t2'][0]:02d}+{r['raw_t2'][1]:02d}" + (" ✅2/2!" if r["raw_2z2"] else ""),
                        "Które inne okno trafiło 2/2?": ", ".join(other_hit_wins) if other_hit_wins else "—"
                    })
                xray_details_by_win[w_val] = pd.DataFrame(det_rows)

            st.session_state["v39_gap_df"] = pd.DataFrame(gap_rows).drop(columns=["raw_both", "raw_max2", "raw_avg2"])
            st.session_state["v39_xray_df"] = pd.DataFrame(xray_rows)
            st.session_state["v39_xray_details"] = xray_details_by_win
            st.session_state["v39_gap_msg"] = (
                f"📏 **PODSUMOWANIE V39 ({ab_max} gier | {mode_tag}):** "
                f"Najwięcej `2/2`: **{best_both_row[f'Zakres ({mode_tag})']}** ({best_both_row['Pełne 2/2 (%)']}, {best_both_row['2/2: Śr. / Med. / MAX']}) | "
                f"Najniższy rekord przerwy `2/2`: **{best_safe_row[f'Zakres ({mode_tag})']}** ({best_safe_row['2/2: Śr. / Med. / MAX']})."
            )

        if "v39_gap_msg" in st.session_state: st.success(st.session_state["v39_gap_msg"])
        if "v39_gap_df" in st.session_state:
            st.markdown("##### 📊 A. Porównanie odstępów dla 3 progów trafień (`2/2` vs `Min. 1 z pary` vs `TOP 5: 2+`)")
            st.dataframe(st.session_state["v39_gap_df"], hide_index=True, use_container_width=True)
        if "v39_xray_df" in st.session_state:
            st.markdown("##### 🩻 B. Rentgen Najdłuższej Przerwy bez `2/2`")
            st.dataframe(st.session_state["v39_xray_df"], hide_index=True, use_container_width=True)
        if "v39_xray_details" in st.session_state and st.session_state["v39_xray_details"]:
            avail_w = list(st.session_state["v39_xray_details"].keys())
            sel_xray_w = st.radio(
                "🔍 Podgląd losowanie po losowaniu dla rekordowej przerwy wybranego okna:",
                options=avail_w, index=avail_w.index(7) if 7 in avail_w else 0,
                format_func=lambda x: f"Okno {x}", horizontal=True, key="v39_xray_detail_pick"
            )
            st.dataframe(st.session_state["v39_xray_details"][sel_xray_w], hide_index=True, use_container_width=True, height=340)

    # =================================================================
    # 🔬 MODUŁ 3: TESTY A/B V39
    # =================================================================
    with st.expander(f"🔬 TESTY A/B V39 (Cała baza: {ab_max} gier — porównaj strategie i wszystkie 8 okien)", expanded=False):
        ab_len_opts = [x for x in [100, 250, 500] if x < ab_max] + [ab_max]
        c_ab1, c_ab2 = st.columns([1.05, 1.15])
        with c_ab1:
            ab_len = st.radio(
                "📊 Liczba losowań w teście:",
                options=ab_len_opts, index=len(ab_len_opts) - 1,
                format_func=lambda x: f"Cała baza ({x})" if x == ab_max else f"{x} gier",
                horizontal=True, key="v39_ab_len"
            )
        with c_ab2:
            ab_win = st.radio(
                "⚙️ Okno do Testu 1:",
                options=all_windows, index=all_windows.index(7),
                horizontal=True, key="v39_ab_win"
            )

        b_t1, b_t2 = st.columns(2)
        with b_t1:
            run_t1 = st.button(f"🚀 Test 1: Mieszana vs Surowy vs Świeże vs Echo ({ab_len}g, O.{ab_win})", use_container_width=True, key="v39_btn_t1")
        with b_t2:
            run_t2 = st.button(f"📊 Test 2: Wszystkie 8 Okien [{mode_tag}] ({ab_len}g)", use_container_width=True, key="v39_btn_t2")

        if run_t1:
            prog = st.progress(0, text=f"Porównuję strategie V39 na {ab_len} losowaniach (Okno {ab_win})...")
            r_mix_div = eval_v39_with_gaps(ab_win, active_mode, "mixed_div", ab_len, with_echo=True)
            prog.progress(0.30)
            r_raw = eval_v39_with_gaps(ab_win, active_mode, "raw", ab_len)
            prog.progress(0.60)
            r_fresh = eval_v39_with_gaps(ab_win, active_mode, "fresh_pair", ab_len)
            prog.progress(0.85)
            r_alt = eval_v39_with_gaps(ab_win, "no_blue" if active_mode == "hybrid" else "hybrid", "mixed_div", ab_len)
            prog.progress(1.0)
            prog.empty()

            def mk_row(lbl, d):
                pb = d["p_any"] + d["p_both"]
                pb_pct = (pb / (ab_len * 2.0)) * 100.0
                return {
                    f"Strategia (Okno {ab_win})": lbl,
                    "raw_pb": pb_pct, "raw_pa": d["p_any"] / ab_len * 100.0,
                    "Para #1+#2 (na 1 kulę)": f"{pb_pct:.2f}% ({pb}/{ab_len*2})",
                    "Min. 1 z pary": f"{d['p_any']/ab_len*100:.1f}% (MAX {d['g_any']['max_gap']}g)",
                    "Pełne 2/2": f"{d['p_both']/ab_len*100:.2f}% ({d['p_both']}x)",
                    "Odstęp 2/2 (Śr. / MAX)": f"{d['avg_gap']:.1f}g / max {d['max_gap']}g",
                    "#1 / #2 / #3": f"{d['s1_h']/ab_len*100:.1f}% / {d['s2_h']/ab_len*100:.1f}% / {d['s3_h']/ab_len*100:.1f}%",
                    "TOP 5: 0/5 | 2+": f"0/5: {d['z0_5']/ab_len*100:.1f}% | 2+: {d['t5_2p']/ab_len*100:.1f}%"
                }

            alt_lbl = "⬜ Bez Nieb. V39: Mieszana Para" if active_mode == "hybrid" else "🔄 Hybryda V39: Mieszana Para"
            curr_lbl = "🔄 Hybryda V39" if active_mode == "hybrid" else "⬜ Bez Nieb. V39"
            rows_t1 = [
                mk_row(f"🛡️ {curr_lbl}: Mieszana Para (2 strefy)", r_mix_div),
                mk_row(f"📋 {curr_lbl}: Surowy Ranking", r_raw),
                mk_row(f"🟢 {curr_lbl}: Czyste Świeże (bez 🔴)", r_fresh),
                mk_row(alt_lbl, r_alt),
                {
                    f"Strategia (Okno {ab_win})": f"⚡ MIKS (#1 + #1 Echo T+2 | {curr_lbl})",
                    "raw_pb": ((r_mix_div["mix_any"] + r_mix_div["mix_both"]) / (ab_len * 2.0)) * 100.0,
                    "raw_pa": r_mix_div["mix_any"] / ab_len * 100.0,
                    "Para #1+#2 (na 1 kulę)": f"{((r_mix_div['mix_any']+r_mix_div['mix_both'])/(ab_len*2.0))*100:.2f}% ({r_mix_div['mix_any']+r_mix_div['mix_both']}/{ab_len*2})",
                    "Min. 1 z pary": f"{r_mix_div['mix_any']/ab_len*100:.1f}% ({r_mix_div['mix_any']}/{ab_len})",
                    "Pełne 2/2": f"{r_mix_div['mix_both']/ab_len*100:.2f}% ({r_mix_div['mix_both']}x)",
                    "Odstęp 2/2 (Śr. / MAX)": "-",
                    "#1 / #2 / #3": f"Echo pudeł: {r_mix_div['echo_hits']/max(1,r_mix_div['echo_tot'])*100:.1f}%",
                    "TOP 5: 0/5 | 2+": "-"
                },
            ]
            best_t1 = max(rows_t1, key=lambda x: (x["raw_pb"], x["raw_pa"]))
            rows_t1.append({
                f"Strategia (Okno {ab_win})": "🎲 Losowy wybór (teoria Keno 20/70)",
                "raw_pb": 28.57, "raw_pa": 49.28,
                "Para #1+#2 (na 1 kulę)": "28.57% (baza)", "Min. 1 z pary": "49.28% (~9-11g)",
                "Pełne 2/2": "7.87% (baza)", "Odstęp 2/2 (Śr. / MAX)": "11.7g / ~60-75g",
                "#1 / #2 / #3": "28.6% / 28.6% / 28.6%", "TOP 5: 0/5 | 2+": "0/5: 17.5% | 2+: 44.4%"
            })
            st.session_state["v39_t1_df"] = pd.DataFrame(rows_t1).drop(columns=["raw_pb", "raw_pa"])
            st.session_state["v39_t1_msg"] = (
                f"🏆 **WYNIK TESTU 1 ({ab_len} gier, Okno {ab_win}):** **{best_t1[f'Strategia (Okno {ab_win})']}** — "
                f"Para na 1 kulę: **{best_t1['Para #1+#2 (na 1 kulę)']}** ({best_t1['raw_pb'] - 28.57:+.2f} pkt proc. vs losowe `28.57%`) | "
                f"Pełne 2/2: **{best_t1['Pełne 2/2']}** | Odstęp 2/2: **{best_t1['Odstęp 2/2 (Śr. / MAX)']}**."
            )

        if run_t2:
            prog = st.progress(0, text=f"Testuję wszystkie 8 okien V39 [{mode_tag}] na {ab_len} grach...")
            rows_t2 = []
            for idx_w, w_val in enumerate(all_windows):
                d = eval_v39_with_gaps(w_val, active_mode, active_pf, ab_len)
                pb = d["p_any"] + d["p_both"]
                pb_pct = (pb / (ab_len * 2.0)) * 100.0
                rows_t2.append({
                    f"Okno ({mode_tag})": f"Okno {w_val}", "raw_pb": pb_pct,
                    "Para #1+#2 (na 1 kulę)": f"{pb_pct:.2f}% ({pb}/{ab_len*2})",
                    "Min. 1 z pary": f"{d['p_any']/ab_len*100:.1f}% (MAX {d['g_any']['max_gap']}g)",
                    "Pełne 2/2": f"{d['p_both']/ab_len*100:.2f}% ({d['p_both']}x)",
                    "Odstęp 2/2 (Śr. / MAX)": f"{d['avg_gap']:.1f}g / max {d['max_gap']}g",
                    "#1 / #2 / #3": f"{d['s1_h']/ab_len*100:.1f}% / {d['s2_h']/ab_len*100:.1f}% / {d['s3_h']/ab_len*100:.1f}%",
                    "TOP 5: 2+ traf.": f"{d['t5_2p']/ab_len*100:.1f}% (MAX {d['g_t5']['max_gap']}g)"
                })
                prog.progress((idx_w + 1) / len(all_windows))
            prog.empty()
            rows_t2.sort(key=lambda x: -x["raw_pb"])
            st.session_state["v39_t2_df"] = pd.DataFrame(rows_t2).drop(columns=["raw_pb"])
            st.session_state["v39_t2_msg"] = (
                f"🏆 **NAJLEPSZE OKNO V39 NA {ab_len} GRACH ({mode_tag}):** **{rows_t2[0][f'Okno ({mode_tag})']}** — "
                f"Para #1+#2: **{rows_t2[0]['Para #1+#2 (na 1 kulę)']}** | Pełne 2/2: **{rows_t2[0]['Pełne 2/2']}** | Odstęp 2/2: **{rows_t2[0]['Odstęp 2/2 (Śr. / MAX)']}**."
            )

        if "v39_t1_msg" in st.session_state: st.success(st.session_state["v39_t1_msg"])
        if "v39_t1_df" in st.session_state: st.dataframe(st.session_state["v39_t1_df"], hide_index=True, use_container_width=True)
        if "v39_t2_msg" in st.session_state: st.info(st.session_state["v39_t2_msg"])
        if "v39_t2_df" in st.session_state: st.dataframe(st.session_state["v39_t2_df"], hide_index=True, use_container_width=True)

    # =================================================================
    # OBLICZENIE WSZYSTKICH 8 OKIEN (5–15) — PREKALKULACJA POD 40 LOSOWAŃ
    # =================================================================
    win_scorers = {}
    win_summary = {}
    win_live_top5 = {}
    consensus_cnt = defaultdict(int)
    consensus_score = defaultdict(float)

    for w_val in all_windows:
        sc = build_scorer_v39(w_val, max(eval_long, max_table_bt) + 6, engine_mode=active_mode, pair_mode=active_pf)
        win_scorers[w_val] = sc
        cands_now, _, _, _, _ = sc(latest_idx, return_df=False)
        t5_now = cands_now[:5]
        win_live_top5[w_val] = t5_now

        for idx_k, r_k in enumerate(t5_now[:3]):
            bv = int(r_k["Liczba"])
            consensus_cnt[bv] += 1
            consensus_score[bv] += float(r_k["Score"]) * (1.2 if idx_k < 2 else 0.8)

        p_any_30 = p_both_30 = p_any_10 = p_both_10 = p_rec5 = 0
        t5_2p_30 = t5_2p_10 = 0
        s_hits_30 = [0, 0, 0, 0, 0]
        s_hits_10 = [0, 0, 0, 0, 0]
        ph_chron = []
        t5_chron = []

        for step_i in range(eval_long - 1, -1, -1):
            t_s = latest_idx - 1 - step_i
            cands_s, _, _, _, _ = sc(t_s, return_df=False)
            nxt = all_sets[t_s + 1]
            hf = [cands_s[k]["Liczba"] in nxt for k in range(5)]
            hc = sum(1 for x in hf if x)
            ph = (1 if hf[0] else 0) + (1 if hf[1] else 0)
            ph_chron.append(ph)
            t5_chron.append(1 if hc >= 2 else 0)

            if hc >= 2:
                t5_2p_30 += 1
                if step_i < eval_short: t5_2p_10 += 1
            for k in range(5):
                if hf[k]:
                    s_hits_30[k] += 1
                    if step_i < eval_short: s_hits_10[k] += 1
            if ph >= 1:
                p_any_30 += 1
                if step_i < eval_short: p_any_10 += 1
                if step_i < 5: p_rec5 += 1
            if ph == 2:
                p_both_30 += 1
                if step_i < eval_short: p_both_10 += 1

        ball_pct_30 = ((p_any_30 + p_both_30) / (eval_long * 2.0)) * 100.0
        power = calc_rolling_power(ph_chron, t5_chron)

        win_summary[w_val] = {
            "w_val": w_val, "power": power,
            "p_any_30": p_any_30, "p_both_30": p_both_30, "ball_pct_30": ball_pct_30,
            "p_any_10": p_any_10, "p_both_10": p_both_10, "p_rec5": p_rec5,
            "t5_2p_30": t5_2p_30, "t5_2p_10": t5_2p_10,
            "s_hits_30": s_hits_30, "s_hits_10": s_hits_10,
            "b1": int(t5_now[0]["Liczba"]), "b2": int(t5_now[1]["Liczba"]), "b3": int(t5_now[2]["Liczba"]),
            "s1": float(t5_now[0]["Score"]), "s2": float(t5_now[1]["Score"]), "s3": float(t5_now[2]["Score"]),
            "p1": int(t5_now[0]["pos_nr"]), "p2": int(t5_now[1]["pos_nr"]), "p3": int(t5_now[2]["pos_nr"]),
            "z1": t5_now[0]["Strefa"], "z2": t5_now[1]["Strefa"], "z3": t5_now[2]["Strefa"],
            "t1_lbl": t5_now[0]["Typ"], "t2_lbl": t5_now[1]["Typ"]
        }

    ranked_windows = sorted(all_windows, key=lambda w: win_summary[w]["power"], reverse=True)
    ranked_short = sorted(short_windows, key=lambda w: win_summary[w]["power"], reverse=True)

    if leader_mode == "auto_short":
        best_win = ranked_short[0]
        second_win = ranked_short[1]
        leader_badge_txt = f"🎯 AUTO KRÓTKIE (5–8) ➔ OKNO {best_win}"
    elif leader_mode == "pin_7":
        best_win = 7
        second_win = [w for w in ranked_short if w != 7][0]
        leader_badge_txt = "📌 STAŁE OKNO 7"
    else:
        best_win = ranked_windows[0]
        second_win = ranked_windows[1]
        leader_badge_txt = f"🔄 AUTO LIDER (5–15) ➔ OKNO {best_win}"

    w1, w2 = win_summary[best_win], win_summary[second_win]
    alt_basket_win = second_win

    # PASEK PULSU POWTÓREK
    last1_rep = repeats_series[-1]
    last3_avg = sum(repeats_series[-3:]) / 3.0
    pulse_html = []
    for r_v, d_id in zip(repeats_series[-20:], all_ids[-20:]):
        bg, col, brd = ("rgba(0,230,118,0.32)", "#00e676", "#00e676") if r_v >= 7 else (("rgba(255,209,102,0.18)", "#ffd166", "#8a7535") if r_v >= 5 else ("rgba(255,77,109,0.24)", "#ff6b6b", "#ff4d6d"))
        pulse_html.append(
            f"<div style='display:inline-flex; flex-direction:column; align-items:center; min-width:25px; padding:2px 3px; "
            f"border:1px solid {brd}; border-radius:5px; background:{bg};'>"
            f"<span style='font-size:12px; font-weight:900; color:{col}; line-height:13px;'>{r_v}</span>"
            f"<span style='font-size:7px; color:#9da3af; line-height:8px;'>{str(d_id)[-3:]}</span></div>"
        )
    st.markdown(
        f"<div style='background:#131722; border:1.5px solid #333945; border-radius:10px; padding:10px 14px; margin-bottom:14px; font-family:sans-serif;'>"
        f"<div style='font-size:12px; color:#d0d7de; margin-bottom:6px;'>"
        f"📈 <b>Puls powtórek T ➔ T+1 (ost. 20 gier):</b> ostatnia gra: <b style='color:#ffd166;'>{last1_rep} powt.</b> | "
        f"śr. 3 gier: <b>{last3_avg:.1f}</b> (norma bazy: {avg_global_rep:.2f}) | rytm aktywnego (Okno {best_win}, ost. 5g): <b style='color:#00e676;'>{w1['p_rec5']}/5</b>"
        f"</div><div style='display:flex; flex-wrap:wrap; gap:4px;'>{''.join(pulse_html)}</div></div>",
        unsafe_allow_html=True
    )

    # =================================================================
    # ⚡ GENERATOR CZĘSTYCH DUBLETÓW 2/2 NA ŻYWO (PODPIĘTY POD AKTYWNE OKNO best_win!)
    # =================================================================
    live_sys_bundle = build_freq_systems_for_window(win_scorers[best_win], win_scorers[alt_basket_win], latest_idx)
    live_sys_map = {
        f"🎯 Okno {best_win}: System TOP 3 (3 pary — balans koszt/częstość)": "main_top3",
        f"🔥 Okno {best_win}: System TOP 4 (6 par — bardzo częste 2/2)": "main_top4",
        f"🚀 Okno {best_win}: System TOP 5 (10 par — prawie co 2. gra)": "main_top5",
        f"🧺 Koszyk O.{best_win} + O.{alt_basket_win} (1–2 pary)": "basket_2",
        f"1️⃣ Okno {best_win}: Tylko 1 Para #1+#2": "main_1p",
    }
    sel_live_sys = st.radio(
        f"⚡ System częstego 2/2 dla aktywnego Okna {best_win} na losowanie #{target_draw_id} (godz. {target_time_str}):",
        options=list(live_sys_map.keys()),
        index=0, horizontal=True, key="v39_live_sys_radio"
    )
    sys_key = live_sys_map[sel_live_sys]

    sys_flags_30 = []
    sys_pairs_30_tot = 0
    sys_pairs_30_wins = 0
    for ci in range(eval_long):
        t_s = latest_idx - eval_long + ci
        nxt = all_sets[t_s + 1]
        bs = build_freq_systems_for_window(win_scorers[best_win], win_scorers[alt_basket_win], t_s)
        plist = bs[sys_key][0]
        sys_pairs_30_tot += len(plist)
        wh = sum(1 for a, b in plist if (a in nxt and b in nxt))
        sys_pairs_30_wins += wh
        sys_flags_30.append(wh >= 1)
    sg30 = analyze_boolean_gaps(sys_flags_30)

    live_pairs_list, live_base_balls = live_sys_bundle[sys_key]
    pairs_pills_html = " &nbsp; ".join(
        f"<span style='display:inline-block; background:#e63946; color:#fff; font-weight:900; font-size:17px; "
        f"padding:3px 10px; border-radius:8px; border:2px solid #ffd166; margin-bottom:5px;'>{a:02d} + {b:02d}</span>"
        for a, b in live_pairs_list
    )

    if live_base_balls is not None:
        base_str = " · ".join(f"<b style='color:#00e676; font-size:16px;'>{b:02d}</b>" for b in live_base_balls)
        sub_sys_info = (
            f"Kule bazowe (Okno {best_win}): {base_str} &nbsp;|&nbsp; "
            f"Liczba par w systemie: <b>{len(live_pairs_list)}</b> &nbsp;|&nbsp; "
            f"Możesz zagrać te pary osobno lub jako 1 zakład na <b>{len(live_base_balls)} liczby</b>."
        )
    else:
        sub_sys_info = (
            f"Okno {best_win}: <b>{live_sys_bundle['pm'][0]:02d}+{live_sys_bundle['pm'][1]:02d}</b> &nbsp;|&nbsp; "
            f"Okno {alt_basket_win}: <b>{live_sys_bundle['pa'][0]:02d}+{live_sys_bundle['pa'][1]:02d}</b> "
            f"(unikalnych par: <b>{len(live_pairs_list)}</b>)"
        )

    st.markdown(
        f"<div style='background:linear-gradient(135deg, rgba(16,38,68,0.97) 0%, rgba(10,22,42,0.99) 100%); "
        f"border:2.5px solid #00b4d8; border-radius:13px; padding:14px 18px; margin-bottom:14px; font-family:sans-serif;'>"
        f"<div style='display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; margin-bottom:10px;'>"
        f"<div style='font-size:15px; font-weight:900; color:#90e0ef;'>{sel_live_sys} — NA #{target_draw_id} ({target_time_str})</div>"
        f"<div style='font-size:12px; color:#ffd166; font-weight:bold;'>"
        f"📊 Ost. 30g (Okno {best_win}): gry z 2/2: <b>{sg30['hits']}/30 ({sg30['hits']/eval_long*100:.0f}%)</b> | "
        f"MAX przerwa w 30g: <b>{sg30['max_gap']}g</b> | Teraz bez 2/2: <b>{sg30['curr_gap']}g</b> | "
        f"Wygranych par: <b>{sys_pairs_30_wins}/{sys_pairs_30_tot} ({sys_pairs_30_wins/max(1,sys_pairs_30_tot)*100:.1f}%)</b>"
        f"</div></div>"
        f"<div style='margin-bottom:8px; line-height:36px;'>{pairs_pills_html}</div>"
        f"<div style='font-size:12px; color:#d0d7de;'>{sub_sys_info}</div>"
        f"</div>",
        unsafe_allow_html=True
    )

    # =================================================================
    # GŁÓWNY PANEL TYPÓW V39
    # =================================================================
    c_b1, c_b2, c_b3 = consensus_cnt[w1["b1"]], consensus_cnt[w1["b2"]], consensus_cnt[w1["b3"]]
    is_3rd_ok = (w1["s_hits_30"][2] >= 9 and w1["s3"] >= 58.0)

    third_html = (
        f"<div style='display:inline-flex; align-items:center; gap:10px; background:rgba(0,230,118,0.18); border:2px solid #00e676; border-radius:10px; padding:9px 14px;'>"
        f"<div><div style='font-size:13px; color:#00e676; font-weight:900;'>➕ 3. LICZBA DO TOP 3 ({w1['z3']} — SILNA):</div>"
        f"<div style='font-size:11px; color:#b9f6ca;'>Typ #3 (Poz.{w1['p3']:02d} | 30g: {w1['s_hits_30'][2]}/30 | w {c_b3}/8 okn.)</div></div>"
        f"<span style='font-size:28px; font-weight:900; color:#fff; background:#0077b6; padding:3px 13px; border-radius:8px; border:2px solid #00e676;'>{w1['b3']:02d}</span></div>"
        if is_3rd_ok else
        f"<div style='display:inline-flex; align-items:center; gap:10px; background:rgba(255,255,255,0.05); border:1.5px dashed #8a94a6; border-radius:10px; padding:9px 14px;'>"
        f"<div><div style='font-size:12px; color:#ffd166; font-weight:800;'>➕ 3. LICZBA DO TOP 3 ({w1['z3']}):</div>"
        f"<div style='font-size:11px; color:#9da3af;'>Typ #3 (Poz.{w1['p3']:02d} | 30g: {w1['s_hits_30'][2]}/30 | w {c_b3}/8 okn.)</div></div>"
        f"<span style='font-size:24px; font-weight:800; color:#d0d7de; background:#2b3548; padding:2px 11px; border-radius:7px; border:1px solid #8a94a6;'>{w1['b3']:02d}</span></div>"
    )

    sorted_cons = sorted(consensus_cnt.items(), key=lambda x: (-x[1], -consensus_score[x[0]]))[:5]
    cons_str = " &nbsp;|&nbsp; ".join(f"<b>{b:02d}</b> ({cnt}/8 okn.)" for b, cnt in sorted_cons)

    hero_v39_html = (
        f"<div style='background: linear-gradient(135deg, rgba(14, 48, 35, 0.98) 0%, rgba(9, 28, 21, 0.99) 100%); "
        f"border: 3px solid #ffd166; border-radius: 14px; padding: 16px 20px; margin-bottom: 14px; "
        f"box-shadow: 0 6px 20px rgba(255, 209, 102, 0.22); font-family: sans-serif;'>"
        f"<div style='display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; background:rgba(0,0,0,0.55); "
        f"border:2px solid #00e676; border-radius:9px; padding:10px 16px; margin-bottom:14px;'>"
        f"<div style='font-size:16px; font-weight:900; color:#00e676;'>"
        f"{leader_badge_txt} [{mode_tag}] NA: <span style='color:#fff; background:#e63946; padding:3px 10px; border-radius:6px; font-size:18px;'>#{target_draw_id} (godz. {target_time_str})</span>"
        f"</div>"
        f"<div style='font-size:13px; color:#ffd166; font-weight:bold;'>"
        f"🏆 Okno {best_win} (Para #1+#2 w 30g: <b>{w1['p_any_30']}/30 = {w1['p_any_30']/eval_long*100:.0f}%</b>, 2/2: <b>{w1['p_both_30']}x</b>, śr./kulę: <b>{w1['ball_pct_30']:.1f}%</b> | 10g: <b>{w1['p_any_10']}/10</b>)"
        f"</div></div>"
        f"<div style='display:flex; flex-wrap:wrap; gap:14px; align-items:center; margin-bottom:12px;'>"
        f"<div style='display:inline-flex; align-items:center; gap:12px; background:rgba(0,0,0,0.65); border:3px solid #ffd166; border-radius:12px; padding:10px 18px; box-shadow:0 0 16px rgba(255,209,102,0.4);'>"
        f"<div>"
        f"<div style='font-size:14px; color:#ffd166; font-weight:900;'>👑 2 GŁÓWNE LICZBY (OKNO {best_win}):</div>"
        f"<div style='font-size:11px; color:#e6e6e6;'>"
        f"<b>#1: Poz.{w1['p1']:02d}</b> ({w1['z1']}, {w1['t1_lbl']} | 30g: {w1['s_hits_30'][0]}/30) &nbsp;|&nbsp; "
        f"<b>#2: Poz.{w1['p2']:02d}</b> ({w1['z2']}, {w1['t2_lbl']} | 30g: {w1['s_hits_30'][1]}/30)"
        f"</div></div>"
        f"<span style='font-size:32px; font-weight:900; color:#fff; background:#e63946; padding:3px 15px; border-radius:9px; border:2.5px solid #ffd166;'>{w1['b1']:02d}</span>"
        f"<span style='font-size:32px; font-weight:900; color:#fff; background:#e63946; padding:3px 15px; border-radius:9px; border:2.5px solid #ffd166;'>{w1['b2']:02d}</span>"
        f"</div>{third_html}</div>"
        f"<div style='display:flex; flex-wrap:wrap; justify-content:space-between; gap:10px; font-size:13px; color:#e6e6e6; padding-top:8px; border-top:1px solid rgba(255,255,255,0.16);'>"
        f"<div>🥈 <b>2. Wybór (Okno {second_win} — 30g: {w2['p_any_30']}/30, 2/2: {w2['p_both_30']}x):</b> "
        f"Para: <b style='color:#00e676; font-size:16px;'>{w2['b1']:02d}, {w2['b2']:02d}</b> (+3.: <b>{w2['b3']:02d}</b>)</div>"
        f"<div>🔥 <b>Zgodność TOP 3 okien:</b> <span style='color:#ffd166;'>{cons_str}</span></div>"
        f"</div></div>"
    )
    st.markdown(hero_v39_html, unsafe_allow_html=True)

    # TABELA 1: ZESTAWIENIE 8 NIEZALEŻNYCH OKIEN (5–15)
    st.subheader(f"📊 1. Zestawienie Niezależnych Okien (5–15) — Skuteczność V39 na #{target_draw_id}")
    win_rows = []
    for r_i, w_val in enumerate(ranked_windows):
        wi, t5_w = win_summary[w_val], win_live_top5[w_val]
        if w_val == best_win:
            tr_st = "background:rgba(255,209,102,0.18); border-left:4px solid #ffd166; border-bottom:2px solid #ffd166;"
            r_bdg = "<span style='background:#ffd166; color:#000; font-weight:900; padding:3px 8px; border-radius:6px; font-size:12px;'>🎯 AKTYWNE</span>"
        elif w_val in short_windows and r_i <= 3:
            tr_st = "background:rgba(0,230,118,0.10); border-left:4px solid #00e676; border-bottom:1.5px solid #00e676;"
            r_bdg = f"<span style='background:#00e676; color:#000; font-weight:900; padding:3px 7px; border-radius:6px; font-size:11px;'>KRÓTKIE #{r_i+1}</span>"
        elif r_i == 0:
            tr_st = "background:rgba(0,180,216,0.10); border-left:4px solid #00b4d8; border-bottom:1.5px solid #00b4d8;"
            r_bdg = "<span style='background:#00b4d8; color:#000; font-weight:900; padding:3px 8px; border-radius:6px; font-size:12px;'>🥇 #1 Z 30G</span>"
        else:
            tr_st = "background:#141720; border-bottom:1px solid #262a34;"
            r_bdg = f"<span style='color:#8a94a6; font-size:12px;'>#{r_i+1}</span>"

        pills = []
        for s_k, r_t5 in enumerate(t5_w):
            bv, sh = int(r_t5["Liczba"]), wi["s_hits_30"][s_k]
            if s_k < 2:
                pills.append(
                    f"<span style='display:inline-block; padding:3px 8px; margin:2px; border:2px solid #ffd166; border-radius:6px; "
                    f"background:#e63946; color:#fff; font-weight:900; font-size:13px;'>#{s_k+1}: {bv:02d} <span style='font-size:10px; color:#ffd166;'>({sh}/30)</span></span>"
                )
            else:
                pills.append(
                    f"<span style='display:inline-block; padding:3px 7px; margin:2px; border:1px solid #333945; border-radius:6px; "
                    f"background:#1c202b; color:#b0b8c8; font-size:12px;'>#{s_k+1}: <b>{bv:02d}</b> <span style='font-size:10px; color:#6c7385;'>({sh}/30)</span></span>"
                )

        win_rows.append(f"""
        <tr style='{tr_st}'>
            <td style='padding:8px 10px; white-space:nowrap;'>{r_bdg} &nbsp;<b style='font-size:14px; color:#fff;'>OKNO {w_val}</b></td>
            <td style='padding:8px 10px; text-align:center; white-space:nowrap;'>
                <span style='font-size:13px; font-weight:900; color:#00e676;'>30g: {wi['p_any_30']}/30 ({wi['p_any_30']/eval_long*100:.0f}%) | 2/2: {wi['p_both_30']}x</span><br>
                <span style='font-size:11px; color:#ffd166;'>Śr./kulę: {wi['ball_pct_30']:.1f}% | 10g: {wi['p_any_10']}/10 (2/2: {wi['p_both_10']}x)</span>
            </td>
            <td style='padding:8px 10px; text-align:center; white-space:nowrap;'>
                <span style='font-size:19px; font-weight:900; color:#fff; background:#e63946; padding:3px 10px; border-radius:7px; border:2px solid #ffd166; margin-right:4px;'>{wi['b1']:02d}</span>
                <span style='font-size:19px; font-weight:900; color:#fff; background:#e63946; padding:3px 10px; border-radius:7px; border:2px solid #ffd166; margin-right:6px;'>{wi['b2']:02d}</span>
                <span style='font-size:15px; font-weight:800; color:#00e676; background:#1c2536; padding:3px 8px; border-radius:6px; border:1.5px solid #00e676;'>+{wi['b3']:02d}</span>
            </td>
            <td style='padding:8px 10px; white-space:nowrap;'>{''.join(pills)}</td>
        </tr>
        """)

    tbl1_html = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
        body {{ margin:0; padding:0; background:#0e1117; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
        .tw {{ overflow-x:auto; border:1.5px solid #333945; border-radius:10px; }}
        table {{ width:100%; border-collapse:collapse; }}
        th {{ background:#161922; color:#ffd166; padding:9px 8px; font-size:12px; text-align:center; border-bottom:2px solid #333945; white-space:nowrap; }}
    </style></head><body><div class="tw"><table><thead><tr>
        <th style="text-align:left;">OKNO</th>
        <th>PARA #1+#2 (30g vs 10g)</th>
        <th>🎯 PARA #1+#2 (+#3)</th>
        <th style="text-align:left;">PEŁNE TOP 5 NA #{target_draw_id}</th>
    </tr></thead><tbody>{''.join(win_rows)}</tbody></table></div></body></html>
    """
    components.html(tbl1_html, height=430, scrolling=True)

    # TABELA 2: CZYTELNA TABELA GŁÓWNA Z OPCJĄ 40 LOSOWAŃ + DIAGNOSTYKĄ
    st.divider()
    c_s1, c_s2 = st.columns([1.3, 0.9])
    with c_s1:
        auto_lbl = f"⭐ Aktywne (Okno {best_win})"
        sel_w_opt = st.radio(
            "⚙️ Okno dla Tabeli nr 2:",
            options=[auto_lbl] + all_windows, index=0, horizontal=True, key="v39_det_win"
        )
        detail_win = best_win if sel_w_opt == auto_lbl else int(sel_w_opt)
    with c_s2:
        detail_bt = st.radio(
            "🧪 Historia w Tabeli nr 2 (losowań):",
            options=[10, 20, 30, 40], index=3, horizontal=True, key="v39_det_bt"
        )

    det_scorer = win_scorers[detail_win]
    df_pred, latest_win_freq, latest_win_t1, latest_modes_set = det_scorer(latest_idx, return_df=True)
    top5_now = df_pred.head(5)

    def fmt_sub(k_pos, b_m):
        return f"P{k_pos:02d}" if is_no_blue else f"P{k_pos:02d}|M.{b_m:02d}"

    bt_rows = []
    slot_hits_bt = [0, 0, 0, 0, 0]
    det_mp_live, _ = get_echo_candidates_at_t(det_scorer, latest_idx)
    live_echo_cell = " ".join(
        f"<span style='padding:2px 6px; border:1.5px solid #e0aaff; border-radius:5px; background:#7b2cbf; color:#fff; font-weight:900; font-size:12px;'>{c['Liczba']:02d}</span>"
        for c in det_mp_live
    ) if det_mp_live else "<span style='color:#00e676; font-size:10px;'>2/2 trafiły!</span>"

    live_cells = []
    for k in range(5):
        r = top5_now.iloc[k]
        bv, kp, bm = int(r["Liczba"]), int(r["pos_nr"]), int(r["blue_m"])
        sub = fmt_sub(kp, bm)
        if k < 2:
            box = (
                f"<div style='display:inline-flex; flex-direction:column; align-items:center; justify-content:center; "
                f"width:54px; height:38px; border:2.5px solid #ffd166; border-radius:7px; background:#e63946; color:#fff; font-weight:900;'>"
                f"<span style='font-size:14px; line-height:14px;'>🎯{bv:02d}</span>"
                f"<span style='font-size:8px; color:#ffd166; line-height:9px;'>{sub}</span></div>"
            )
        elif k == 2:
            box = (
                f"<div style='display:inline-flex; flex-direction:column; align-items:center; justify-content:center; "
                f"width:54px; height:38px; border:2px dashed #00e676; border-radius:7px; background:#0077b6; color:#fff; font-weight:bold;'>"
                f"<span style='font-size:13px; line-height:13px;'>+{bv:02d}</span>"
                f"<span style='font-size:8px; color:#b9f6ca; line-height:9px;'>{sub}</span></div>"
            )
        else:
            box = (
                f"<div style='display:inline-flex; flex-direction:column; align-items:center; justify-content:center; "
                f"width:52px; height:36px; border:1px solid #3c4252; border-radius:6px; background:#1c202b;'>"
                f"<span style='font-size:13px; color:#d0d7de; line-height:14px;'>{bv:02d}</span>"
                f"<span style='font-size:8px; color:#8a94a6; line-height:9px;'>{sub}</span></div>"
            )
        live_cells.append(f"<td style='padding:5px 3px; text-align:center; border-right:1px solid #333945;'>{box}</td>")

    lb1, lb2 = int(top5_now.iloc[0]["Liczba"]), int(top5_now.iloc[1]["Liczba"])
    lp1, lp2 = int(top5_now.iloc[0]["pos_nr"]), int(top5_now.iloc[1]["pos_nr"])
    bt_rows.append(f"""
    <tr style='background:linear-gradient(90deg, rgba(255,209,102,0.22) 0%, rgba(0,230,118,0.18) 100%); border-top:2.5px solid #ffd166; border-bottom:3px solid #ffd166;'>
        <td style='padding:7px 6px; color:#ffd166; font-weight:900; white-space:nowrap; font-size:11px;'>🔥 #{last_draw_id}<br><span style='font-size:9px; color:#fff;'>({last_time_str})</span></td>
        <td style='padding:7px 6px; font-weight:900; color:#00e676; white-space:nowrap; font-size:12px; border-right:2px solid #ffd166;'>🎯 #{target_draw_id}<br><span style='font-size:9px; color:#ffd166;'>({target_time_str})</span></td>
        <td style='padding:7px 6px; text-align:center; white-space:nowrap; border-right:2px solid #ffd166;'>
            <span style='padding:3px 6px; border:2px solid #ffd166; border-radius:6px; background:#e63946; color:#fff; font-weight:900; font-size:13px;'>{lb1:02d}(P{lp1:02d})</span>
            <span style='padding:3px 6px; border:2px solid #ffd166; border-radius:6px; background:#e63946; color:#fff; font-weight:900; font-size:13px;'>{lb2:02d}(P{lp2:02d})</span>
        </td>
        <td style='padding:7px 6px; text-align:center; white-space:nowrap; border-right:2px solid #c77dff;'>{live_echo_cell}</td>
        {''.join(live_cells)}
        <td style='padding:7px 6px; text-align:center; font-weight:900; font-size:11px; color:#ffd166; border-left:2px solid #ffd166;'>⏳ W GRZE</td>
        <td style='padding:7px 6px; text-align:center; font-weight:900; font-size:11px; color:#00e676;'>#{target_draw_id}</td>
    </tr>
    """)

    echo_bt_hits = echo_bt_tot = 0
    fresh_bt_hits = fresh_bt_tot = red_bt_hits = red_bt_tot = 0
    pair_bt_any = pair_bt_both = top3_2p_bt = top4_2p_bt = 0
    for st_i in range(detail_bt):
        t_s = latest_idx - 1 - st_i
        cands_s, _, _, _, _ = det_scorer(t_s, return_df=False)
        nxt = all_sets[t_s + 1]
        t5_s, t8_s = cands_s[:5], cands_s[:8]
        mp_s, _ = get_echo_candidates_at_t(det_scorer, t_s)

        echo_badges = []
        for cm in mp_s:
            echo_bt_tot += 1
            if cm["Liczba"] in nxt:
                echo_bt_hits += 1
                echo_badges.append(f"<span style='padding:2px 5px; border:1.5px solid #e0aaff; border-radius:4px; background:rgba(157,78,221,0.45); color:#fff; font-weight:bold;'>{cm['Liczba']:02d}🟩</span>")
            else:
                echo_badges.append(f"<span style='color:#7d8597;'>{cm['Liczba']:02d}</span>")
        echo_cell_html = " ".join(echo_badges) if echo_badges else "<span style='color:#4a5568; font-size:10px;'>— (2/2)</span>"

        row_cells = []
        h_flags_5 = []
        for k, rp in enumerate(t5_s):
            bv, kp, bm = int(rp["Liczba"]), int(rp["pos_nr"]), int(rp["blue_m"])
            sub = fmt_sub(kp, bm)
            is_h = (bv in nxt)
            h_flags_5.append(is_h)
            if rp["in_p1"]:
                red_bt_tot += 1
                if is_h: red_bt_hits += 1
            else:
                fresh_bt_tot += 1
                if is_h: fresh_bt_hits += 1

            tint = "background-color:rgba(255,209,102,0.06);" if k < 2 else ""
            if is_h:
                slot_hits_bt[k] += 1
                bc = "#ffd166" if k < 2 else "#00e676"
                box = (
                    f"<div style='display:inline-flex; flex-direction:column; align-items:center; justify-content:center; "
                    f"width:52px; height:34px; border:2px solid {bc}; border-radius:6px; background:rgba(0,230,118,0.30); color:#fff; font-weight:bold;'>"
                    f"<span style='font-size:13px; line-height:13px;'>{bv:02d}</span>"
                    f"<span style='font-size:8px; color:#b9f6ca; line-height:9px;'>{sub}</span></div>"
                )
            else:
                box = (
                    f"<div style='display:inline-flex; flex-direction:column; align-items:center; justify-content:center; "
                    f"width:52px; height:34px; border:1px solid #2b303c; border-radius:6px; background:#151821;'>"
                    f"<span style='font-size:12px; color:#a8b0c0; line-height:13px;'>{bv:02d}</span>"
                    f"<span style='font-size:8px; color:#6c7385; line-height:9px;'>{sub}</span></div>"
                )
            row_cells.append(f"<td style='padding:3px 3px; text-align:center; border-right:1px solid #232731; {tint}'>{box}</td>")

        g1b, g2b = int(t5_s[0]["Liczba"]), int(t5_s[1]["Liczba"])
        g1p, g2p = int(t5_s[0]["pos_nr"]), int(t5_s[1]["pos_nr"])
        g1h, g2h = h_flags_5[0], h_flags_5[1]
        if g1h or g2h: pair_bt_any += 1
        if g1h and g2h: pair_bt_both += 1
        if sum(h_flags_5[:3]) >= 2: top3_2p_bt += 1
        if sum(h_flags_5[:4]) >= 2: top4_2p_bt += 1

        b1_html = f"<span style='padding:2px 5px; border:1.5px solid #ffd166; border-radius:4px; background:rgba(255,209,102,0.30); color:#fff; font-weight:bold;'>{g1b:02d}(P{g1p:02d})🟩</span>" if g1h else f"<span style='color:#9da3af;'>{g1b:02d}(P{g1p:02d})</span>"
        b2_html = f"<span style='padding:2px 5px; border:1.5px solid #00e676; border-radius:4px; background:rgba(0,230,118,0.28); color:#fff; font-weight:bold;'>{g2b:02d}(P{g2p:02d})🟩</span>" if g2h else f"<span style='color:#9da3af;'>{g2b:02d}(P{g2p:02d})</span>"

        h5 = sum(1 for x in h_flags_5 if x)
        h8 = sum(1 for r in t8_s if r["Liczba"] in nxt)
        h5c = "#00e676" if h5 >= 2 else ("#ffd166" if h5 == 1 else "#6c7385")
        h5bg = "rgba(0,230,118,0.16)" if h5 >= 2 else "transparent"

        bt_rows.append(f"""
        <tr style='border-bottom:1px solid #262a34;'>
            <td style='padding:5px 6px; color:#9da3af; white-space:nowrap; font-size:11px;'>#{all_ids[t_s]}<br><span style='font-size:9px; color:#6c7385;'>({all_times[t_s]})</span></td>
            <td style='padding:5px 6px; font-weight:bold; color:#fff; white-space:nowrap; font-size:11px; border-right:2px solid #333945;'>#{all_ids[t_s+1]}</td>
            <td style='padding:5px 6px; text-align:center; white-space:nowrap; font-size:11px; border-right:2px solid #333945;'>{b1_html} &nbsp; {b2_html}</td>
            <td style='padding:5px 6px; text-align:center; white-space:nowrap; font-size:11px; border-right:2px solid #333945; background:rgba(157,78,221,0.06);'>{echo_cell_html}</td>
            {''.join(row_cells)}
            <td style='padding:5px 6px; text-align:center; font-weight:bold; font-size:12px; color:{h5c}; background:{h5bg}; border-left:2px solid #333945;'>{h5} / 5</td>
            <td style='padding:5px 6px; text-align:center; font-weight:bold; font-size:12px; color:#4da6ff;'>{h8} / 8</td>
        </tr>
        """)

    st.markdown(f"### 📋 2. Tabela Główna V39 (Okno {detail_win} | **{mode_tag}**) — na **#{target_draw_id} ({target_time_str})**")

    pair_bt_ball_pct = ((pair_bt_any + pair_bt_both) / (detail_bt * 2.0)) * 100.0
    st.caption(
        f"🩺 **Diagnostyka {detail_bt} gier (Okno {detail_win}):** "
        f"Para #1+#2: **{pair_bt_any}/{detail_bt} ({pair_bt_any/detail_bt*100:.0f}%)**, 2/2: **{pair_bt_both}x**, śr./kulę: **{pair_bt_ball_pct:.1f}%** | "
        f"🎯 TOP 3 (2+): **{top3_2p_bt}/{detail_bt} ({top3_2p_bt/detail_bt*100:.0f}%)** | "
        f"🔥 TOP 4 (2+): **{top4_2p_bt}/{detail_bt} ({top4_2p_bt/detail_bt*100:.0f}%)** | "
        f"🟢 Świeże: **{fresh_bt_hits}/{max(1,fresh_bt_tot)} ({fresh_bt_hits/max(1,fresh_bt_tot)*100:.1f}%)** | "
        f"🔴 z T-1: **{red_bt_hits}/{max(1,red_bt_tot)} ({red_bt_hits/max(1,red_bt_tot)*100:.1f}%)**"
    )

    hdrs = []
    for k in range(5):
        hc = slot_hits_bt[k]
        if k < 2:
            hdrs.append(f"<th style='background:#4a3805; color:#ffd166; border-top:3px solid #ffd166; border-left:2px solid #ffd166; border-right:2px solid #ffd166;'>👑 TYP #{k+1}<br><span style='font-size:10px; color:#fff;'>({hc}/{detail_bt} = {hc/detail_bt*100:.0f}%)</span></th>")
        elif k == 2:
            hdrs.append(f"<th style='background:#083d25; color:#00e676; border-top:2px dashed #00e676;'>➕ TYP #3<br><span style='font-size:9px; color:#b9f6ca;'>({hc}/{detail_bt} = {hc/detail_bt*100:.0f}%)</span></th>")
        else:
            hdrs.append(f"<th style='color:#d0d7de;'>Typ #{k+1}<br><span style='font-size:9px; color:#8a94a6;'>({hc}/{detail_bt})</span></th>")

    echo_bt_pct = (echo_bt_hits / max(1, echo_bt_tot)) * 100.0
    tbl2_html = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
        body {{ margin:0; padding:0; background:#0e1117; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
        .tc {{ max-height:680px; overflow:auto; border:1.5px solid #ffd166; border-radius:10px; }}
        table {{ width:100%; border-collapse:collapse; }}
        thead {{ position:sticky; top:0; background:#161922; z-index:20; border-bottom:2px solid #333945; }}
        th {{ padding:7px 5px; text-align:center; color:#e6e6e6; font-size:11px; white-space:nowrap; background:#161922; }}
    </style></head><body><div class="tc"><table><thead><tr>
        <th style="text-align:left;">Z losowania</th>
        <th style="text-align:left; border-right:2px solid #333945;">Do (T+1)</th>
        <th style="border-right:2px solid #333945; color:#ffd166;">👑 Para #1+#2</th>
        <th style="border-right:2px solid #333945; color:#e0aaff; background:#241438;">🔄 Echo T+2<br><span style="font-size:9px; color:#c77dff;">({echo_bt_hits}/{echo_bt_tot} = {echo_bt_pct:.0f}%)</span></th>
        {''.join(hdrs)}
        <th style="border-left:2px solid #333945; color:#00e676;">TOP 5</th>
        <th style="color:#4da6ff;">TOP 8</th>
    </tr></thead><tbody>{''.join(bt_rows)}</tbody></table></div></body></html>
    """
    components.html(tbl2_html, height=700, scrolling=False)

    # TABELA 3 (RANKING 20 LICZB) + TABELA 4
    col_r3, col_r4 = st.columns([1.45, 0.95], gap="large")
    with col_r3:
        st.markdown(f"#### 📊 3. Pełny Ranking 20 liczb z #{last_draw_id} ➔ na #{target_draw_id} (Okno {detail_win} | {mode_tag})")
        drop_cols = ["pos_nr", "zone", "in_p1", "blue_m", "w15_hits", "pw_pct", "b_pct", "is_overheated", "bt1_past", "is_super_leader"]
        if is_no_blue:
            drop_cols.append("🟦 Kolumna M")
        df_disp = df_pred.drop(columns=drop_cols).copy()

        col_cfg = {
            "Rank": st.column_config.TextColumn("Typ #", width="small"),
            "Pozycja": st.column_config.TextColumn("Pozycja" if is_no_blue else "Poz. (🟦 M.)", width="small"),
            "Strefa": st.column_config.TextColumn("Strefa", width="small"),
            "Liczba": st.column_config.NumberColumn("Kula", width="small"),
            "Typ": st.column_config.TextColumn("Wejście", width="small"),
            "Score": st.column_config.ProgressColumn("Siła (Score)", format="%.1f pkt", min_value=0, max_value=100),
            "Status V39": st.column_config.TextColumn("Status V39", width="medium"),
            "⬜ Własne (okno i 15)": st.column_config.TextColumn(f"⬜ Własne ({detail_win} i 15)", width="medium"),
            "Węzeł": st.column_config.TextColumn("Węzeł", width="medium"),
            "Fala Kuli": st.column_config.TextColumn("Fala Kuli", width="medium"),
            "⭐ Najczęstsza": st.column_config.TextColumn("⭐ Najczęstsza", width="small"),
        }
        if not is_no_blue:
            col_cfg["🟦 Kolumna M"] = st.column_config.TextColumn(f"🟦 Kolumna M ({detail_win})", width="medium")

        st.dataframe(df_disp, column_config=col_cfg, hide_index=True, use_container_width=True, height=520, key="v39_rank_tbl")

    with col_r4:
        st.markdown(f"#### 🔥 4. Najczęściej losowane kule w oknie {detail_win}")
        curr_set_now = all_sets[latest_idx]
        hot_rows = []
        for b_num in range(1, 71):
            fc = latest_win_freq[b_num]
            if fc == 0:
                continue
            in_l = (b_num in curr_set_now)
            pos_l = (all_lists[latest_idx].index(b_num) + 1) if in_l else None
            hot_rows.append({
                "Kula": b_num, "f_r": fc, "t1_r": latest_win_t1[b_num], "in_r": 1 if in_l else 0,
                f"W oknie ({detail_win})": f"{fc}x ({fc/detail_win*100:.0f}%)",
                "Powtórki T+1": f"{latest_win_t1[b_num]}x" if latest_win_t1[b_num] > 0 else "0x",
                "Najczęstsza": "⭐ TAK" if b_num in latest_modes_set else "-",
                "Teraz w grze?": f"✅ Poz. {pos_l:02d}" if in_l else "⏳ Przerwa"
            })
        df_hot = pd.DataFrame(hot_rows).sort_values(
            by=["t1_r", "f_r", "in_r"], ascending=[False, False, False], kind="mergesort"
        ).head(25).drop(columns=["f_r", "t1_r", "in_r"])
        st.dataframe(df_hot, hide_index=True, use_container_width=True, height=520, key="v39_hot_tbl")

# Wywołanie modułu V39:
render_prediction_algorithm(df, default_window=7, default_blue_win=7, default_backtest=40)
