import streamlit as st
import yfinance as yf
import pandas as pd
import pandas_ta as ta
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import datetime
import twstock
import time
import numpy as np
import json
import os
import requests
import xml.etree.ElementTree as ET 
from scipy.signal import argrelextrema

# =============================================================================
# 1. 系統配置
# =============================================================================
st.set_page_config(page_title="台股天眼通 V34.6 Marquee Pro", layout="wide", initial_sidebar_state="expanded")
# =============================================================================
# 🔒 安全認證區 (新增的密碼鎖)
# =============================================================================
def check_password():
    """Returns `True` if the user had the correct password."""
    # 如果已經驗證過，直接回傳 True
    if st.session_state.get("password_correct", False):
        return True

    # 顯示輸入框
    st.markdown("### 🔒 請輸入戰情室密碼")
    password = st.text_input("Password", type="password")
    
    if st.button("登入"):
        # 這裡的 "my_secret_pass" 對應雲端設定的變數名稱
        if password == st.secrets["my_secret_pass"]:
            st.session_state["password_correct"] = True
            st.rerun()  # 密碼對了就重新執行，進入主畫面
        else:
            st.error("❌ 密碼錯誤")
            
    return False

# 如果密碼驗證沒過，就停止執行下面的程式碼
if not check_password():
    st.stop()

# =============================================================================
# 2. 全域變數與檔案存取
# =============================================================================
WATCHLIST_FILE = "watchlist.json"
CHIP_FILE = "chip_data.csv"
GLOSSARY_FILE = "glossary.json"

# 預設術語庫
DEFAULT_GLOSSARY = {
    "RSI": "相對強弱指標 (Relative Strength Index)。\n> 70 代表超買(可能回檔)；\n< 30 代表超賣(可能反彈)。\n50 為多空分界。",
    "MACD": "平滑異同移動平均線。\n由快線(DIF)與慢線(DEA)組成。\n柱狀體(Hist)翻紅為多頭，翻綠為空頭。",
    "多頭": "Bullish。代表市場趨勢向上，買方力道強於賣方，均線呈多頭排列。",
    "空頭": "Bearish。代表市場趨勢向下，賣方力道強於買方，均線呈蓋頭反壓。",
    "盤整": "Neutral。股價在一定區間內上下震盪，無明顯方向，均線糾結。",
    "布林通道": "Bollinger Bands。\n由中軌(月線)、上軌、下軌組成。\n通道壓縮代表變盤在即；K線沿上軌走代表強勢噴出。",
    "乖離率": "Bias。股價與均線的距離。\n正乖離過大容易拉回；負乖離過大容易反彈。",
    "量能倍數": "今日成交量 / 20日均量。\n> 1.5 倍代表明顯出量，可能有主力介入或逃命。",
    "MA5": "5日移動平均線 (週線)。\n短線多空的生命線，站上轉強，跌破轉弱。",
    "MA20": "20日移動平均線 (月線)。\n中線多空的強弱分界，波段操作的重要參考。",
    "MA60": "60日移動平均線 (季線)。\n長線多空的趨勢線，法人操作的重要依據。",
    "主力吸籌": "價漲量增。股價上漲且成交量放大，代表主力資金進場意願高。",
    "主力出貨": "價跌量增。股價下跌但成交量放大，代表主力可能在大舉倒貨。",
    "避雷針": "長上影線。股價開高走低，上方賣壓沉重，通常是短線見頂訊號。",
    "吃貨拉抬": "盤中爆量且股價上漲，顯示有大單敲進。",
    "出貨殺盤": "盤中爆量且股價下跌，顯示有大單調節拋售。"
}

# 全域變數初始化
trends = {'short': 'neutral', 'medium': 'neutral', 'long': 'neutral'}
inds = {}
is_bot = False
bot_score = 0
bot_pats = []   
df = pd.DataFrame() 
name = "載入中..."
ticker = "2330.TW"
news_list = [] 

# 戰術小隊清單
tactical_squads = {
    "📌 自選清單": [],
    "🦁 權值護國軍": ["2330 台積電", "2317 鴻海", "2454 聯發科", "2308 台達電", "2881 富邦金"],
    "🤖 AI 伺服器鏈": ["2382 廣達", "3231 緯創", "6669 緯穎", "2356 英業達", "3017 奇鋐", "2301 光寶科"],
    "🖥️ 面板光電": ["2409 友達", "3481 群創", "8069 元太", "4961 天鈺", "6116 彩晶"],
    "📡 網通與光通訊": ["3596 智易", "6285 啟碁", "5388 中磊", "2345 智邦", "4979 華星光"],
    "🔌 資通訊通路": ["2347 聯強", "3702 大聯大", "3036 文曄", "3005 神基", "2395 研華"],
    "⚡ 重電綠能軍": ["1519 華城", "1513 中興電", "1503 士電", "1514 亞力", "1609 大亞"],
    "🔋 綠能與儲能": ["6806 森崴能源", "9958 世紀鋼", "3708 上緯投控", "6443 元晶", "5309 系統電"],
    "🦾 機器人概念": ["2359 索羅門", "2365 昆盈", "6188 廣明", "2049 上銀", "4576 大銀微系統"],
    "🏗️ 傳產龍頭": ["1101 台泥", "1301 台塑", "1326 台化", "1216 統一", "2105 正新"],
    "🔩 鋼鐵原物料": ["2002 中鋼", "2027 大成鋼", "1605 華新", "2014 中鴻"],
    "🍔 餐飲觀光隊": ["2727 王品", "2753 八方雲集", "2707 晶華", "2618 長榮航", "2610 華航"],
    "🚢 航運艦隊": ["2603 長榮", "2609 陽明", "2615 萬海", "2637 慧洋-KY"],
    "💰 高息 ETF": ["0056 元大高股息", "00878 國泰永續高股息", "00919 群益台灣精選高息", "00929 復華台灣科技優息"]
}

# --- 功能函式 ---
def load_glossary():
    if not os.path.exists(GLOSSARY_FILE):
        save_glossary(DEFAULT_GLOSSARY)
        return DEFAULT_GLOSSARY
    try:
        with open(GLOSSARY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return DEFAULT_GLOSSARY

def save_glossary(data):
    try:
        with open(GLOSSARY_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception as e: print(f"Save glossary error: {e}")

if 'glossary' not in st.session_state:
    st.session_state.glossary = load_glossary()

def explain_html(term, display_text=None, color=None):
    desc = st.session_state.glossary.get(term, "尚無詳細解釋")
    desc = desc.replace("\n", "&#10;") 
    text = display_text if display_text else term
    style = f"color:{color};" if color else ""
    return f'<span class="term-tooltip" data-tooltip="{desc}" style="{style}">{text}</span>'

@st.cache_data(ttl=3600)
def get_stock_db():
    try:
        codes = twstock.codes
        db = [] 
        market_map = {}
        for code, info in codes.items():
            if info.type in ['股票', 'ETF']:
                db.append({"code": code, "name": info.name, "full": f"{code} {info.name}"})
                market_map[code] = info.market
        return db, market_map
    except:
        return [], {}

stock_db, market_map = get_stock_db()
stock_options = [item['full'] for item in stock_db]

def load_watchlist_safe():
    default_list = ["5309 系統電", "4576 大銀微系統", "3596 智易", "3617 碩天", "2105 正新", "2301 光寶科", "1609 大亞", "1503 士電"]
    if os.path.exists(WATCHLIST_FILE):
        try:
            with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
                saved_list = json.load(f)
            cleaned_list = []
            for item in saved_list:
                if any(item.startswith(opt.split(" ")[0]) for opt in stock_options):
                    parts = item.split(" ")
                    code_only = parts[0]
                    match = next((opt for opt in stock_options if opt.startswith(code_only + " ")), item)
                    cleaned_list.append(match)
                else:
                    cleaned_list.append(item)
            return cleaned_list if cleaned_list else default_list
        except: pass
    return default_list

def save_watchlist(codes):
    try:
        with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
            json.dump(codes, f, ensure_ascii=False)
    except Exception as e: print(f"Save error: {e}")

def update_chip_data(stock_code, price, volume, score):
    today = datetime.date.today().strftime("%Y-%m-%d")
    new_row = pd.DataFrame({"Date": [today], "Code": [stock_code], "Close": [price], "Volume": [volume], "BotScore": [score]})
    if os.path.exists(CHIP_FILE):
        try:
            df_hist = pd.read_csv(CHIP_FILE)
            df_hist = df_hist[~((df_hist['Date'] == today) & (df_hist['Code'] == stock_code))]
            df_final = pd.concat([df_hist, new_row], ignore_index=True)
        except: df_final = new_row
    else: df_final = new_row
    df_final.to_csv(CHIP_FILE, index=False)
    return df_final

def get_chip_history(stock_code):
    if os.path.exists(CHIP_FILE):
        try:
            df_hist = pd.read_csv(CHIP_FILE)
            return df_hist[df_hist['Code'] == stock_code]
        except: pass
    return pd.DataFrame()

# Session State
defaults = {
    'focus_stock': "2330",
    'k_period': "日K",
    'favorites': load_watchlist_safe(),
    'alert_threshold': 3.0,
    'show_bbands': True,    
    'show_ai_lines': True,  
    'monitor_page': 1,
    'scan_results': None,
    'show_eagle_chart': False 
}
for k, v in defaults.items():
    if k not in st.session_state: st.session_state[k] = v

# =============================================================================
# 3. CSS 樣式 (更新跑馬燈部分)
# =============================================================================
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;700;900&display=swap');
    * { font-family: 'Noto Sans TC', sans-serif; }
    .stApp { background: linear-gradient(135deg, #0a0a0a 0%, #1a1a2e 100%); }
    
    .term-tooltip { position: relative; cursor: help; border-bottom: 1px dotted #888; display: inline-block; }
    .term-tooltip:hover::after {
        content: attr(data-tooltip); position: absolute; bottom: 125%; left: 50%; transform: translateX(-50%);
        background-color: rgba(20, 20, 35, 0.95); color: #fff; padding: 10px; border-radius: 8px;
        border: 1px solid #00d4ff; white-space: pre-wrap; font-size: 0.9em; font-weight: normal;
        min-width: 200px; max-width: 300px; z-index: 9999; box-shadow: 0 4px 15px rgba(0,0,0,0.5);
    }
    .term-tooltip:hover::before {
        content: ""; position: absolute; top: -5px; left: 50%; margin-left: -5px; border-width: 5px;
        border-style: solid; border-color: #00d4ff transparent transparent transparent; z-index: 9999;
    }

    /* --- Marquee Pro CSS Start --- */
    .marquee-container {
        width: 100%; overflow: hidden; background: rgba(40, 40, 60, 0.9);
        border-bottom: 2px solid #00d4ff; white-space: nowrap; padding: 12px 0; margin-bottom: 15px;
    }
    
    .marquee-content {
        display: inline-block; 
        padding-left: 100%; 
        animation: marquee 35s linear infinite; /* 速度調慢到 35s */
        font-size: 32px; font-weight: bold; color: #00d4ff; 
        text-shadow: 0 0 10px rgba(0, 212, 255, 0.5);
    }
    
    /* 滑鼠懸停時暫停動畫 */
    .marquee-container:hover .marquee-content {
        animation-play-state: paused;
    }

    @keyframes marquee { 
        0% { transform: translate(0, 0); } 
        100% { transform: translate(-100%, 0); } 
    }
    /* --- Marquee Pro CSS End --- */

    .pro-card {
        background: linear-gradient(145deg, #1e1e2e 0%, #16161f 100%);
        border: 1px solid #2a2a3e; border-radius: 12px; padding: 20px;
        box-shadow: 0 8px 32px rgba(0,0,0,0.4); margin-bottom: 20px;
    }
    .monitor-card-v2 {
        background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
        padding: 15px; border-radius: 10px; border-left: 4px solid #444; margin-bottom: 10px;
        transition: all 0.3s ease;
    }
    .monitor-card-v2:hover { transform: scale(1.02); }
    .card-bull { border-left-color: #ff0055; background: linear-gradient(135deg, #1a1a2e 0%, #2e1a1a 100%); }
    .card-bear { border-left-color: #00ff88; background: linear-gradient(135deg, #1a1a2e 0%, #1a2e1a 100%); }
    
    .report-box {
        background: #252535; padding: 15px; border-radius: 10px; border-left: 5px solid #00d4ff;
        margin-bottom: 15px; font-size: 1.05em; line-height: 1.6;
    }
    .report-title { color: #00d4ff; font-weight: bold; font-size: 1.2em; margin-bottom: 5px; }
    
    .conclusion-box {
        background: linear-gradient(90deg, #1a1a2e 0%, #291a2e 100%);
        border: 1px solid #ff0055; border-radius: 10px; padding: 20px;
        margin-bottom: 25px; text-align: center;
    }
    
    .stButton>button { width: 100%; border-radius: 5px; }
    
    .eagle-alert {
        padding: 10px; border-radius: 5px; margin-bottom: 5px;
        display: flex; justify-content: space-between; align-items: center;
        background: rgba(255,255,255,0.05); border-left: 5px solid #888;
    }
    .eagle-pump { border-left-color: #ff0055; background: rgba(255,0,85,0.1); }
    .eagle-dump { border-left-color: #00ff88; background: rgba(0,255,136,0.1); }
</style>
""", unsafe_allow_html=True)

# =============================================================================
# 4. 數據與計算函數
# =============================================================================
def get_ticker(code, market_map):
    market = market_map.get(code, "上市")
    return f"{code}.TWO" if market == "上櫃" else f"{code}.TW"

def get_name_by_code_safe(code):
    for item in stock_db:
        if item['code'] == code: return item['name']
    return code

@st.cache_data(ttl=600)
def fetch_google_news_rss(query_term="台股"):
    try:
        url = f"https://news.google.com/rss/search?q={query_term}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
        resp = requests.get(url, timeout=5)
        root = ET.fromstring(resp.content)
        news_list = []
        for item in root.findall('./channel/item')[:8]:
            title = item.find('title').text
            link = item.find('link').text
            try:
                dt = datetime.datetime.strptime(item.find('pubDate').text, "%a, %d %b %Y %H:%M:%S %Z")
                date_str = dt.strftime("%m/%d %H:%M")
            except: date_str = "最新"
            news_list.append({"title": title, "link": link, "date": date_str})
        return news_list
    except: return []

# [修改] 盤中巨量天眼掃描函式 - 加入排序邏輯
def scan_realtime_burst(tickers_list):
    alerts = []
    unique_codes = list(set(tickers_list))
    if not unique_codes: return []
    
    yf_tickers = []
    meta_map = {}
    for code_full in unique_codes:
        code = code_full.split(" ")[0]
        name = code_full.split(" ")[1] if len(code_full.split(" ")) > 1 else get_name_by_code_safe(code)
        t = get_ticker(code, market_map)
        yf_tickers.append(t)
        meta_map[t] = {"code": code, "name": name}
    
    try:
        data = yf.download(yf_tickers, period="5d", interval="5m", group_by='ticker', progress=False)
        for t in yf_tickers:
            try:
                if len(yf_tickers) == 1: df = data
                else: df = data[t]
                if df.empty or len(df) < 5: continue
                
                df = df.dropna()
                last_bar = df.iloc[-1]
                prev_bars = df.iloc[-4:-1]
                avg_vol_15m = prev_bars['Volume'].mean()
                curr_vol = last_bar['Volume']
                
                if avg_vol_15m > 0 and curr_vol > avg_vol_15m * 1.5 and curr_vol > 50000:
                    vol_ratio = curr_vol / avg_vol_15m
                    time_str = last_bar.name.strftime("%H:%M")
                    
                    if last_bar['Close'] > last_bar['Open']:
                        action = "🔴 吃貨拉抬"
                        css_class = "eagle-pump"
                    elif last_bar['Close'] < last_bar['Open']:
                        action = "🟢 出貨落底"
                        css_class = "eagle-dump"
                    else:
                        action = "⚪ 爆量震盪"
                        css_class = "eagle-alert"
                        
                    alerts.append({
                        "code": meta_map[t]['code'],
                        "name": meta_map[t]['name'],
                        "time": time_str,
                        "ratio": f"{vol_ratio:.1f}x",
                        "action": action,
                        "css": css_class,
                        "price": f"{last_bar['Close']:.2f}"
                    })
            except: continue
    except: pass
    
    # [新增] 排序演算法
    # 優先順序：吃貨(1) > 出貨(2) > 震盪(3)
    # 同類別中，爆量倍數越大越前面 (-float)
    def sort_algorithm(alert):
        type_priority = {
            "🔴 吃貨拉抬": 1,
            "🟢 出貨落底": 2,
            "⚪ 爆量震盪": 3
        }
        prio = type_priority.get(alert['action'], 99)
        ratio_val = float(alert['ratio'].replace('x', ''))
        return (prio, -ratio_val)

    alerts.sort(key=sort_algorithm)
    return alerts

def calculate_ai_trendlines(df, window=20):
    if df.empty or len(df) < window*2: return None, None
    try:
        ilocs_max = argrelextrema(df['High'].values, np.greater_equal, order=window)[0]
        ilocs_min = argrelextrema(df['Low'].values, np.less_equal, order=window)[0]
        upper_line = []
        lower_line = []
        if len(ilocs_max) >= 2:
            p1, p2 = ilocs_max[-2], ilocs_max[-1]
            slope = (df['High'].iloc[p2] - df['High'].iloc[p1]) / (p2 - p1) if p2!=p1 else 0
            upper_line = [slope * (i - p1) + df['High'].iloc[p1] for i in range(len(df))]
        if len(ilocs_min) >= 2:
            p1, p2 = ilocs_min[-2], ilocs_min[-1]
            slope = (df['Low'].iloc[p2] - df['Low'].iloc[p1]) / (p2 - p1) if p2!=p1 else 0
            lower_line = [slope * (i - p1) + df['Low'].iloc[p1] for i in range(len(df))]
        return upper_line, lower_line
    except: return None, None

def calculate_advanced_indicators(df):
    indicators = {}
    if df.empty or len(df) < 20: return indicators 
    try:
        df['RSI'] = ta.rsi(df['Close'], length=14)
        indicators['RSI'] = df['RSI'].iloc[-1] if not df['RSI'].empty else None
        
        macd = ta.macd(df['Close'])
        if macd is not None:
            indicators['MACD_hist'] = macd.iloc[-1]['MACDh_12_26_9']
            
        stoch = ta.stoch(df['High'], df['Low'], df['Close'])
        if stoch is not None:
            indicators['K'] = stoch.iloc[-1]['STOCHk_14_3_3']
            indicators['D'] = stoch.iloc[-1]['STOCHd_14_3_3']
            
        bb = ta.bbands(df['Close'], length=20, std=2)
        if bb is not None:
            df['BBL'] = bb.iloc[:, 0]
            df['BBM'] = bb.iloc[:, 1]
            df['BBU'] = bb.iloc[:, 2]
            
            indicators['BB_Width'] = (df['BBU'].iloc[-1] - df['BBL'].iloc[-1]) / df['BBM'].iloc[-1]
            indicators['Percent_B'] = (df['Close'].iloc[-1] - df['BBL'].iloc[-1]) / (df['BBU'].iloc[-1] - df['BBL'].iloc[-1])
            
    except Exception as e:
        print(f"Indicator Error: {e}")
    return indicators

def analyze_trend_strength(df):
    trends = {'short': 'neutral', 'medium': 'neutral', 'long': 'neutral'}
    if df.empty or len(df) < 60: return trends
    try:
        c = df['Close'].iloc[-1]
        m5 = df['Close'].tail(5).mean(); m20 = df['Close'].tail(20).mean(); m60 = df['Close'].tail(60).mean()
        trends['short'] = 'bullish' if c > m5 else 'bearish'
        trends['medium'] = 'bullish' if m5 > m20 else 'bearish'
        trends['long'] = 'bullish' if m20 > m60 else 'bearish'
    except: pass
    return trends

def enhanced_bot_detection(df):
    if df.empty or len(df) < 20: return False, "資料不足", 0, []
    try:
        last = df.iloc[-1]
        vol_ma = df['Volume'].tail(20).mean()
        vol_ratio = last['Volume'] / vol_ma if vol_ma > 0 else 0
        score = int(min(vol_ratio * 15, 100))
        is_bot = vol_ratio > 2.0
        pats = []
        if vol_ratio > 3: pats.append(f"爆量 {vol_ratio:.1f}x")
        if (last['High']-last['Close']) > (last['Close']-last['Open'])*2: pats.append("避雷針")
        return is_bot, "", score, pats
    except: return False, "", 0, []

def generate_ai_report(name, price, trends, inds, bot_score):
    report = {"short": "", "mid": "", "long": "", "prediction": ""}
    rsi = inds.get('RSI', 50); rsi = 50 if rsi is None else rsi
    
    kw_rsi = explain_html("RSI")
    kw_bull = explain_html("多頭")
    kw_bb = explain_html("布林通道")

    if trends['short'] == 'bullish':
        report['short'] = f"短期強勢，股價站上 {explain_html('MA5')}，{kw_rsi} {rsi:.1f} 顯示動能充沛。"
    else:
        report['short'] = f"短期轉弱，股價跌破 {explain_html('MA5')}，{kw_rsi} {rsi:.1f} 顯示動能不足。"

    if trends['medium'] == 'bullish':
        report['mid'] = f"中期趨勢向上，月線 {explain_html('MA20')} 支撐強勁，波段操作可續抱。"
    else:
        report['mid'] = f"中期趨勢受阻，上方有均線反壓，建議保守觀望。"

    if trends['long'] == 'bullish':
        report['long'] = f"長期架構維持{kw_bull}排列，季線 {explain_html('MA60')} 向上，大方向無虞。"
    else:
        report['long'] = "長期架構轉空，季線下彎，資金應避免過度重壓。"

    bb_width = inds.get('BB_Width', 0.1)
    pct_b = inds.get('Percent_B', 0.5)
    
    if bb_width < 0.05: report['prediction'] = f"⚠️ **變盤預警**：{kw_bb}壓縮，即將出現大行情表態。"
    elif pct_b > 1.0: report['prediction'] = f"🔥 **噴出訊號**：股價沿{kw_bb}上軌運行，強勢特徵但需防回檔。"
    elif pct_b < 0: report['prediction'] = f"❄️ **超跌訊號**：跌破{kw_bb}下軌，隨時可能反彈。"
    else: report['prediction'] = f"⚖️ **區間震盪**：在{kw_bb}內正常波動，適合高出低進。"

    return report

def generate_market_consensus(news_list, trends, total_score):
    consensus = ""
    news_sentiment = "中性"
    if news_list:
        latest_title = news_list[0]['title']
        if any(x in latest_title for x in ['漲', '高', '強', '旺', '買']): news_sentiment = "偏多"
        elif any(x in latest_title for x in ['跌', '弱', '殺', '崩', '賣']): news_sentiment = "偏空"
    
    trend_summary = "多頭排列" if trends['medium'] == 'bullish' else "空方控盤"
    
    if total_score >= 70:
        consensus = f"👑 **極度強勢**：技術面呈{trend_summary}，且近期消息面（{news_sentiment}）配合，建議順勢操作。"
    elif total_score >= 50:
        consensus = f"📈 **震盪偏多**：雖然技術面呈{trend_summary}，但需留意市場雜音，適合拉回佈局。"
    elif total_score >= 30:
        consensus = f"👀 **觀望整理**：多空拉鋸不明顯，技術指標顯示動能不足，建議多看少做。"
    else:
        consensus = f"📉 **弱勢修正**：技術面轉弱，籌碼面可能有鬆動跡象，建議保守減碼。"
        
    return consensus, news_list[0]['title'] if news_list else "暫無重大新聞"

# [掃描器功能]
def scan_market_trends_v2(target_codes):
    results = []
    tickers_map = {}
    for item in target_codes:
        code = item.split(" ")[0]
        name = item.split(" ")[1] if len(item.split(" ")) > 1 else code
        t = get_ticker(code, market_map)
        tickers_map[t] = {"code": code, "name": name}
    
    tickers = list(tickers_map.keys())
    if not tickers: return []

    try:
        data = yf.download(tickers, period="6mo", progress=False, group_by='ticker')
        for t in tickers:
            try:
                if len(tickers) == 1: df = data
                else: df = data[t]
                if df.empty or len(df) < 60: continue
                df = df.dropna()
                c = df['Close'].iloc[-1]
                o = df['Open'].iloc[-1]
                v = df['Volume'].iloc[-1]
                ma5 = df['Close'].tail(5).mean()
                ma20 = df['Close'].tail(20).mean()
                ma60 = df['Close'].tail(60).mean()
                rsi = ta.rsi(df['Close'], length=14).iloc[-1]
                macd_df = ta.macd(df['Close'])
                if macd_df is not None: macd_hist = macd_df['MACDh_12_26_9'].iloc[-1]
                else: macd_hist = 0
                bias = (c - ma20) / ma20 * 100
                vol_ma20 = df['Volume'].tail(20).mean()
                vol_ratio = v / vol_ma20 if vol_ma20 > 0 else 0
                bar_color = 1 if c > o else -1
                chip_proxy = "中性"
                if vol_ratio > 1.5 and bar_color == 1: chip_proxy = "🔴 主力吸籌"
                elif vol_ratio > 1.5 and bar_color == -1: chip_proxy = "🟢 主力出貨"
                elif vol_ratio < 0.6: chip_proxy = "⚪ 散戶觀望"
                score = 0
                if c > ma5: score += 15
                if ma5 > ma20: score += 15
                if ma20 > ma60: score += 15
                if macd_hist > 0: score += 15
                if 50 <= rsi <= 75: score += 20 
                elif rsi > 75: score += 5 
                elif rsi < 30: score += 5 
                if vol_ratio > 1.2 and bar_color == 1: score += 15 
                score = min(score, 100) 
                signal = ""
                if c > ma20 and df['Close'].iloc[-2] < ma20: signal = "🚀 突破月線"
                elif c < ma20 and df['Close'].iloc[-2] > ma20: signal = "⚠️ 跌破月線"
                elif rsi < 30: signal = "❄️ 超賣醞釀"
                elif rsi > 75: signal = "🔥 過熱警戒"
                elif macd_hist > 0 and macd_df['MACDh_12_26_9'].iloc[-2] < 0: signal = "🟡 黃金交叉"
                macd_status = "多頭" if macd_hist > 0 else "空頭"
                
                results.append({
                    "代號": tickers_map[t]['code'],
                    "名稱": tickers_map[t]['name'],
                    "現價": c,
                    "AI多方分": score,
                    "RSI": round(rsi, 1),
                    "MACD": macd_status,
                    "乖離率%": round(bias, 2),
                    "量能倍數": round(vol_ratio, 2),
                    "籌碼動向": chip_proxy,
                    "訊號": signal
                })
            except: continue
    except Exception as e: print(e)
    results.sort(key=lambda x: x['AI多方分'], reverse=True)
    return results

def create_enhanced_sparkline_v2(data, color_hex):
    fig = make_subplots(rows=2, cols=1, row_heights=[0.7, 0.3], vertical_spacing=0.05, shared_xaxes=True)
    y_data = data['Close']; x_data = data.index
    fig.add_trace(go.Scatter(x=x_data, y=y_data, mode='lines', line=dict(color=color_hex, width=2.5), fill='tozeroy', fillcolor=f"rgba{tuple(int(color_hex.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)) + (0.15,)}"), row=1, col=1)
    avg_price = y_data.mean()
    fig.add_hline(y=avg_price, line_dash="dot", line_color="gray", line_width=1, row=1, col=1)
    colors = ['rgba(255,0,85,0.5)' if c>=o else 'rgba(0,255,136,0.5)' for c,o in zip(data['Close'], data['Open'])]
    fig.add_trace(go.Bar(x=x_data, y=data['Volume'], marker_color=colors, showlegend=False), row=2, col=1)
    fig.update_xaxes(visible=False, row=1, col=1); fig.update_yaxes(visible=False, row=2, col=1)
    if len(y_data) > 0:
        y_min, y_max = y_data.min(), y_data.max()
        padding = (y_max - y_min) * 0.1 if y_max != y_min else y_max * 0.01
        fig.update_layout(
            margin=dict(l=35, r=5, t=5, b=20), height=120,
            paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', showlegend=False,
            xaxis=dict(visible=True, type='date', tickformat='%H:%M', nticks=3, tickfont=dict(size=8, color='#888'), showgrid=False),
            yaxis=dict(visible=True, range=[y_min - padding, y_max + padding], tickfont=dict(size=9, color='#888'), showgrid=False)
        )
    return fig

def fetch_monitor_data_v2(stock_list_raw, page=1, per_page=8):
    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page
    target_list = stock_list_raw[start_idx:end_idx]
    tickers, meta_map = [], {}
    for item in target_list:
        parts = item.split(" ")
        code = parts[0]
        name = parts[1] if len(parts) > 1 else get_name_by_code_safe(code)
        t = get_ticker(code, market_map)
        tickers.append(t)
        meta_map[t] = {"code": code, "name": name}
    if not tickers: return {}, []
    data_map = {}
    try:
        df = yf.download(tickers, period="5d", interval="5m", group_by='ticker', progress=False, auto_adjust=True)
        for t in tickers:
            current_code = meta_map[t]['code']
            try:
                if len(tickers) == 1: sdf = df
                else: sdf = df[t]
            except:
                try: alt = t.replace(".TW", ".TWO") if ".TW" in t else t.replace(".TWO", ".TW"); continue 
                except: continue
            if sdf is None or sdf.empty: continue
            try:
                if sdf.index.tz is None: sdf.index = sdf.index.tz_localize('UTC')
                sdf.index = sdf.index.tz_convert('Asia/Taipei')
            except: pass
            sdf = sdf.dropna()
            if sdf.empty: continue
            try:
                last = sdf.iloc[-1]
                last_date = sdf.index[-1].date()
                prev_data = sdf[sdf.index.date < last_date]
                prev = prev_data.iloc[-1]['Close'] if not prev_data.empty else sdf.iloc[0]['Open']
                pct = (last['Close'] - prev)/prev * 100 if prev!=0 else 0
                color = "#ff0055" if pct >= 0 else "#00ff88"
                spark_df = sdf[sdf.index.date == last_date]
                if len(spark_df) < 5: spark_df = sdf.tail(20)
                data_map[current_code] = {"name": meta_map[t]['name'], "price": last['Close'], "pct": pct, "color": color, "spark_df": spark_df}
            except: continue
    except: pass
    return data_map, target_list

def get_main_chart_data_v2(ticker, period):
    pmap = {"1分K":("5d","1m"), "5分K":("1mo","5m"), "15分K":("2mo","15m"), "60分K":("3mo","60m"), "日K":("2y","1d"), "週K":("5y","1wk"), "月K":("10y","1mo")}
    p, i = pmap.get(period, ("1y", "1d"))
    try:
        df = yf.download(ticker, period=p, interval=i, progress=False)
        if isinstance(df.columns, pd.MultiIndex): df.columns = df.columns.droplevel(1)
        if df.empty: return pd.DataFrame()
        return df
    except: return pd.DataFrame()

# [修復] 增加 key_suffix 並應用到 plotly_chart，徹底解決 Duplicate Key 問題
def render_technical_analysis_chart(df, ticker_code, ticker_name, key_suffix=""):
    if df.empty:
        st.warning("⚠️ 無數據可繪圖")
        return

    df['MA5'] = ta.sma(df['Close'], 5); df['MA20'] = ta.sma(df['Close'], 20); df['MA60'] = ta.sma(df['Close'], 60)
    inds = calculate_advanced_indicators(df)
    trends = analyze_trend_strength(df)
    is_bot, bot_msg, bot_score, bot_pats = enhanced_bot_detection(df)
    u_line, l_line = calculate_ai_trendlines(df) if st.session_state.show_ai_lines else (None, None)
    
    st.markdown(f'<div class="chart-title">🎯 {ticker_name} ({ticker_code})</div>', unsafe_allow_html=True)
    c_opt1, c_opt2 = st.columns([6,2])
    with c_opt2: style = st.selectbox("圖表類型", ["K線","收盤線"], key=f"style_{ticker_code}_{key_suffix}")
    
    col_main, col_side = st.columns([3, 1])
    with col_main:
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, row_heights=[0.6, 0.2, 0.2], vertical_spacing=0.03)
        date_fmt = '%Y-%m-%d' if st.session_state.k_period in ["日K","週K","月K"] else '%m-%d %H:%M'
        df['DateStr'] = df.index.strftime(date_fmt)
        
        if style == "K線":
            fig.add_trace(go.Candlestick(x=df['DateStr'], open=df['Open'], high=df['High'], low=df['Low'], close=df['Close'], name="Price", increasing_line_color='#ff0055', decreasing_line_color='#00ff88'), row=1, col=1)
        else:
            fig.add_trace(go.Scatter(x=df['DateStr'], y=df['Close'], line=dict(color='#FFD700'), name="Price"), row=1, col=1)
        
        if 'MA5' in df.columns: fig.add_trace(go.Scatter(x=df['DateStr'], y=df['MA5'], line=dict(color='#00BFFF', width=1), name="MA5"), row=1, col=1)
        if 'MA20' in df.columns: fig.add_trace(go.Scatter(x=df['DateStr'], y=df['MA20'], line=dict(color='#FFD700', width=1), name="MA20"), row=1, col=1)
        
        if st.session_state.show_bbands and 'BBU' in df.columns:
            fig.add_trace(go.Scatter(x=df['DateStr'], y=df['BBU'], line=dict(color='rgba(255,255,255,0.3)', width=1), name="Upper"), row=1, col=1)
            fig.add_trace(go.Scatter(x=df['DateStr'], y=df['BBL'], line=dict(color='rgba(255,255,255,0.3)', width=1), fill='tonexty', fillcolor='rgba(255,255,255,0.05)', name="Lower"), row=1, col=1)
        
        if st.session_state.show_ai_lines and u_line is not None:
             fig.add_trace(go.Scatter(x=df['DateStr'], y=u_line, line=dict(color='red', width=1, dash='dot'), name="壓力線"), row=1, col=1)
             fig.add_trace(go.Scatter(x=df['DateStr'], y=l_line, line=dict(color='green', width=1, dash='dot'), name="支撐線"), row=1, col=1)

        colors = ['#ff0055' if c>=o else '#00ff88' for c,o in zip(df['Close'], df['Open'])]
        fig.add_trace(go.Bar(x=df['DateStr'], y=df['Volume'], marker_color=colors, name="Vol"), row=2, col=1)
        
        try:
            macd_df = ta.macd(df['Close'])
            if macd_df is not None:
                fig.add_trace(go.Scatter(x=df['DateStr'], y=macd_df['MACD_12_26_9'], line=dict(color='#00BFFF', width=1.5), name="MACD"), row=3, col=1)
                fig.add_trace(go.Scatter(x=df['DateStr'], y=macd_df['MACDs_12_26_9'], line=dict(color='#FFD700', width=1.5), name="Signal"), row=3, col=1)
                hist_vals = macd_df['MACDh_12_26_9']
                h_colors = ['#ff0055' if h >= 0 else '#00ff88' for h in hist_vals]
                fig.add_trace(go.Bar(x=df['DateStr'], y=hist_vals, marker_color=h_colors, name="Hist"), row=3, col=1)
        except: pass

        fig.update_layout(template="plotly_dark", height=700, margin=dict(l=0,r=0,t=0,b=0), paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', hovermode="x unified")
        
        # [Fix] 這裡加上了 key 參數，確保圖表唯一性
        st.plotly_chart(fig, use_container_width=True, key=f"chart_{ticker_code}_{key_suffix}")

    with col_side:
        st.markdown('<div class="pro-card">', unsafe_allow_html=True)
        st.markdown(f"#### 📈 {explain_html('MACD', '趨勢雷達')}", unsafe_allow_html=True)
        
        t_map = {'short': '短期', 'medium': '中期', 'long': '長期'}
        v_map = {'bullish': '多頭', 'bearish': '空頭', 'neutral': '盤整'}
        t_col = {'bullish':'#ff0055', 'bearish':'#00ff88', 'neutral':'#aaa'}
        
        for k, v in trends.items():
            zh_key = t_map.get(k, k) 
            zh_val = v_map.get(v, v)
            label_html = explain_html(zh_val, zh_val, color=t_col[v])
            st.markdown(f"**{zh_key}**: {label_html}", unsafe_allow_html=True)
            
        st.markdown('</div>', unsafe_allow_html=True)
        
        # [修復] 使用 markdown 模擬 info 框以支援 HTML tooltip
        ai_report = generate_ai_report(ticker_name, df['Close'].iloc[-1], trends, inds, bot_score)
        st.markdown(f"""
        <div style="background-color:rgba(0, 180, 255, 0.1); padding:15px; border-left:5px solid #00b4ff; border-radius:5px; margin-bottom:10px;">
            💡 <b>AI 建議</b>：{ai_report['prediction']}
        </div>
        """, unsafe_allow_html=True)
        
        if is_bot:
            st.markdown('<div class="alert-box alert-success">', unsafe_allow_html=True)
            st.markdown(f"**⚠️ {explain_html('主力吸籌', '主力異常')} ({bot_score})**", unsafe_allow_html=True)
            for p in bot_pats: st.markdown(f"• {explain_html(p.split(' ')[0], p)}", unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)

# =============================================================================
# 5. 應用程式邏輯
# =============================================================================
news_for_marquee = fetch_google_news_rss("台股 指數") 
marquee_text = " | ".join([f"{n['title']} ({n['date']})" for n in news_for_marquee]) if news_for_marquee else "歡迎使用台股天眼通 V34.6 Marquee Pro..."
st.markdown(f"""
<div class="marquee-container">
    <div class="marquee-content">
        📢 {marquee_text} &nbsp;&nbsp;&nbsp;&nbsp; 🚀 系統連線正常 &nbsp;&nbsp;&nbsp;&nbsp; 📊 資料來源: Yahoo Finance
    </div>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### 🎯 TACTICAL COMMAND")
    search_query = st.text_input("輸入代號/名稱", placeholder="如: 2330")
    if search_query:
        matches = [i['full'] for i in stock_db if search_query in i['code'] or search_query in i['name']]
        if matches:
            selected_add = st.selectbox("搜尋結果", matches[:10])
            if st.button("➕ 加入我的最愛"):
                if selected_add not in st.session_state.favorites:
                    st.session_state.favorites.append(selected_add)
                    save_watchlist(st.session_state.favorites)
                    st.success(f"已加入 {selected_add}")
                    time.sleep(0.5); st.rerun()
                else: st.warning("已在清單中")
        else: st.warning("無結果")

    sq = st.selectbox("⚔️ 戰術小隊", list(tactical_squads.keys()))
    if sq != "📌 自選清單": st.session_state.favorites = tactical_squads[sq]
    
    with st.expander("📺 監控與分頁", expanded=True):
        total_stocks = len(st.session_state.favorites)
        st.caption(f"目前監控總數: {total_stocks}")
        page_size = 8
        total_pages = max(1, (total_stocks + page_size - 1) // page_size)
        st.session_state.monitor_page = st.number_input("切換分頁", min_value=1, max_value=total_pages, value=st.session_state.monitor_page)
        
        stock_to_del = st.selectbox("選擇刪除", ["(不刪除)"] + st.session_state.favorites)
        if stock_to_del != "(不刪除)":
            if st.button("🗑️ 確認刪除"):
                st.session_state.favorites.remove(stock_to_del)
                save_watchlist(st.session_state.favorites)
                st.rerun()
        auto_refresh = st.toggle("⚡ 自動刷新", value=False)
    
    with st.expander("🔔 圖表與進階", expanded=False):
        st.session_state.alert_threshold = st.slider("警報閾值(%)", 1.0, 10.0, 3.0)
        st.session_state.show_bbands = st.checkbox("布林通道", value=True)
        st.session_state.show_ai_lines = st.checkbox("AI 趨勢線", value=True)
    
    st.info(f"📍 鎖定: {st.session_state.focus_stock} {get_name_by_code_safe(st.session_state.focus_stock)}")
    if st.button("🔄 重整"): st.cache_data.clear(); st.rerun()
    
    if st.button("📚 更新術語庫"):
        st.session_state.glossary = load_glossary()
        st.success("術語庫已重新載入")

if auto_refresh: time.sleep(15); st.rerun()

st.title("🛰️ TACTICAL STOCK ANALYZER V34.6")

# =============================================================================
# 盤中巨量天眼 (Eagle Eye) 顯示區
# =============================================================================
all_scan_targets = []
for k, v in tactical_squads.items():
    all_scan_targets.extend(v)
all_scan_targets = list(set(all_scan_targets))

eagle_alerts = scan_realtime_burst(all_scan_targets)

if eagle_alerts:
    with st.expander(f"🦅 盤中巨量天眼 (Intraday Burst) - 偵測到 {len(eagle_alerts)} 檔異常標的", expanded=True):
        st.markdown(f"<small>監控範圍：全戰術小隊 ({len(all_scan_targets)}檔) | 觸發條件：5分K成交量 > 15分均量 1.5倍</small>", unsafe_allow_html=True)
        
        cols = st.columns(3)
        for i, alert in enumerate(eagle_alerts):
            with cols[i % 3]:
                action_html = explain_html(alert['action'].split(' ')[1], alert['action'])
                st.markdown(f"""
                <div class="eagle-alert {alert['css']}">
                    <div>
                        <div style="font-weight:bold; font-size:1.1em;">{alert['code']} {alert['name']}</div>
                        <div style="font-size:0.9em; color:#ddd;">⏰ {alert['time']} | 💲 {alert['price']}</div>
                    </div>
                    <div style="text-align:right;">
                        <div style="font-weight:bold; font-size:1.1em;">{action_html}</div>
                        <div style="font-size:0.8em; opacity:0.8;">爆量 {alert['ratio']}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
                
                if st.button(f"📉 分析 {alert['name']}", key=f"eagle_btn_{i}", use_container_width=True):
                    st.session_state.focus_stock = alert['code']
                    st.session_state.show_eagle_chart = True
                    st.rerun()
else:
    st.info("🦅 盤中巨量天眼：目前全市場交易平穩，無異常爆量標的。")

# [新增] Eagle Eye 即時圖表區
if st.session_state.get('show_eagle_chart', False):
    st.markdown("---")
    st.markdown(f"### 🎯 Eagle Eye 深度鎖定：{st.session_state.focus_stock}")
    
    ee_ticker = get_ticker(st.session_state.focus_stock, market_map)
    ee_df = get_main_chart_data_v2(ee_ticker, st.session_state.k_period)
    ee_name = get_name_by_code_safe(st.session_state.focus_stock)
    
    if not ee_df.empty:
        # [Fix] 呼叫函式時加入 key_suffix="eagle"
        render_technical_analysis_chart(ee_df, st.session_state.focus_stock, ee_name, key_suffix="eagle")
    else:
        st.error("暫時無法取得該股數據")

    if st.button("❌ 關閉分析 (收起圖表)", type="primary"):
        st.session_state.show_eagle_chart = False
        st.rerun()
    st.markdown("---")

# =============================================================================

# 全域預載資料
code = st.session_state.focus_stock
name = get_name_by_code_safe(code)
ticker = get_ticker(code, market_map)
df_main = get_main_chart_data_v2(ticker, st.session_state.k_period)

trends_main = {'short': 'neutral', 'medium': 'neutral', 'long': 'neutral'}
inds_main = {}
is_bot_main = False
bot_score_main = 0
if not df_main.empty:
    trends_main = analyze_trend_strength(df_main)
    inds_main = calculate_advanced_indicators(df_main)
    is_bot_main, _, bot_score_main, _ = enhanced_bot_detection(df_main)

# =============================================================================
# 6. 介面呈現 (Tabs)
# =============================================================================
tab1, tab2, tab3, tab4, tab5 = st.tabs(["🚀 戰情監控", "📊 技術分析", "📰 情報中心", "🎓 專家洞察", "⚡ 全域深度掃描"])

with tab1:
    monitor_data, target_list = fetch_monitor_data_v2(st.session_state.favorites, page=st.session_state.monitor_page, per_page=8)
    def set_focus(c): st.session_state.focus_stock = c
    st.markdown(f"### 🖥️ 8-CORE WALL (Page {st.session_state.monitor_page})")
    for r in range(2):
        cols = st.columns(4)
        for c_idx, col in enumerate(cols):
            idx = r*4 + c_idx
            if idx < len(target_list):
                c_code = target_list[idx].split(" ")[0]
                full_name_item = target_list[idx]
                with col:
                    if c_code in monitor_data:
                        d = monitor_data[c_code]
                        cls = "card-bull" if d['pct']>=0 else "card-bear"
                        st.markdown(f"""
                        <div class="monitor-card-v2 {cls}">
                            <div style="display:flex; justify-content:space-between; color:#aaa; font-size:0.9em;"><b>{c_code}</b> <span>{d['pct']:+.2f}%</span></div>
                            <div style="font-size:1.1em; font-weight:900; color:#fff; white-space:nowrap; overflow:hidden;">{d['name']}</div>
                            <div style="font-size:1.4em; font-weight:900; color:{d['color']}">{d['price']:.2f}</div>
                        </div>""", unsafe_allow_html=True)
                        if not d['spark_df'].empty:
                            fig = create_enhanced_sparkline_v2(d['spark_df'], d['color'])
                            st.plotly_chart(fig, use_container_width=True, config={'staticPlot':False,'displayModeBar':False})
                        
                        b1, b2 = st.columns(2)
                        with b1:
                            if st.button("🎯 鎖定", key=f"btn_{c_code}", use_container_width=True): 
                                set_focus(c_code); st.rerun()
                        with b2:
                            if st.button("🗑️ 刪除", key=f"del_{c_code}", use_container_width=True):
                                if full_name_item in st.session_state.favorites:
                                    st.session_state.favorites.remove(full_name_item)
                                    save_watchlist(st.session_state.favorites)
                                    st.rerun()
                    else: st.markdown(f"<div class='monitor-card-v2'>Loading {c_code}...</div>", unsafe_allow_html=True)

with tab2:
    st.session_state.k_period = st.selectbox("週期", ["1分K","5分K","15分K","60分K","日K","週K","月K"], index=4)
    # [Fix] 呼叫函式時加入 key_suffix="main"
    render_technical_analysis_chart(df_main, code, name, key_suffix="main")

with tab3:
    st.markdown(f'<div class="chart-title">📰 {name} 情報</div>', unsafe_allow_html=True)
    c1, c2 = st.columns([2,1])
    news_list = fetch_google_news_rss(name) 
    with c1:
        st.markdown('<div class="pro-card"><h4>📡 新聞快訊 (Google RSS)</h4>', unsafe_allow_html=True)
        if news_list:
            for n in news_list: st.markdown(f"[{n['title']}]({n['link']}) <span style='color:#666'>| {n['date']}</span>", unsafe_allow_html=True)
        else: st.info("暫無新聞")
        st.markdown('</div>', unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="pro-card"><h4>🎯 華爾街目標</h4>', unsafe_allow_html=True)
        try:
            t_obj = yf.Ticker(ticker)
            info = t_obj.info
            st.markdown(f"評級: **{info.get('recommendationKey', 'N/A').upper()}**")
            mean = info.get('targetMeanPrice')
            if mean and not df_main.empty:
                st.metric("目標價", mean, f"{(mean - df_main['Close'].iloc[-1])/df_main['Close'].iloc[-1]*100:.1f}%")
        except: st.info("暫無評級數據")
        st.markdown('</div>', unsafe_allow_html=True)

with tab4:
    st.markdown(f'<div class="chart-title">🎓 {name} 分析報告</div>', unsafe_allow_html=True)
    if df_main.empty:
        st.error("無數據分析")
    else:
        ts = 0
        if trends_main['short']=='bullish': ts+=15
        if trends_main['medium']=='bullish': ts+=15
        if trends_main['long']=='bullish': ts+=10
        if inds_main.get('RSI') is not None and 40<inds_main['RSI']<70: ts+=5
        
        cs = 50
        if is_bot_main: cs -= min(bot_score_main, 40)
        
        total = ts + cs
        tc = "#ff0055" if total>=70 else ("#FFD700" if total>=40 else "#00ff88")
        
        consensus_text, headline = generate_market_consensus(news_list, trends_main, total)
        st.markdown(f"""
        <div class="conclusion-box">
            <h3 style="color:#ff0055; margin-bottom:10px;">🤖 AI 綜合研判</h3>
            <p style="font-size:1.1em; margin-bottom:10px;">{consensus_text}</p>
            <hr style="border-color:#444;">
            <div style="color:#888; font-size:0.9em;"><b>📌 焦點新聞：</b> {headline}</div>
        </div>
        """, unsafe_allow_html=True)

        c1, c2, c3 = st.columns(3)
        with c1: st.markdown(f'<div class="pro-card" style="text-align:center"><h4>{explain_html("技術分", "技術分")}</h4><h1 style="color:{tc}">{ts*2}</h1></div>', unsafe_allow_html=True)
        with c2: st.markdown(f'<div class="pro-card" style="text-align:center"><h4>{explain_html("籌碼分", "籌碼分")}</h4><h1 style="color:{tc}">{cs*2}</h1></div>', unsafe_allow_html=True)
        with c3: st.markdown(f'<div class="pro-card" style="text-align:center"><h4>綜合總分</h4><h1 style="color:{tc}">{total}</h1></div>', unsafe_allow_html=True)
        
        st.markdown("### 📝 詳細戰略分析")
        ai_report = generate_ai_report(name, df_main['Close'].iloc[-1], trends_main, inds_main, bot_score_main)
        st.markdown(f"""
        <div class="report-box"><div class="report-title">🗡️ 短期戰術</div>{ai_report['short']}</div>
        <div class="report-box"><div class="report-title">🛡️ 中期佈局</div>{ai_report['mid']}</div>
        <div class="report-box"><div class="report-title">🏯 長期趨勢</div>{ai_report['long']}</div>
        <div class="report-box" style=\"border-left-color: #FFD700;\"><div class=\"report-title\" style=\"color: #FFD700;\">🔮 未來推演</div>{ai_report['prediction']}</div>
        """, unsafe_allow_html=True)

        st.markdown("---")
        if st.button("💾 結算並儲存今日籌碼"):
            update_chip_data(code, df_main['Close'].iloc[-1], df_main['Volume'].iloc[-1], bot_score_main)
            st.success(f"已儲存 {code} 籌碼紀錄！")

with tab5:
    st.markdown("### ⚡ 全域 AI 深度掃描 (Click to Analyze)")
    
    col_scan, col_act = st.columns([3,1])
    with col_scan:
        scan_target = st.selectbox("選擇掃描範圍", list(tactical_squads.keys()) + ["🔥 全選 (All Squads)"])
    with col_act:
        st.write("")
        st.write("")
        do_scan = st.button("🚀 開始深度掃描")
    
    if do_scan:
        with st.spinner("AI 正在計算多重指標與籌碼流向..."):
            target_codes = []
            if scan_target == "🔥 全選 (All Squads)":
                for k, v in tactical_squads.items():
                    if k != "📌 自選清單": target_codes.extend(v)
                target_codes = list(set(target_codes))
            else:
                target_codes = tactical_squads[scan_target]
            
            results = scan_market_trends_v2(target_codes)
            if results:
                st.session_state.scan_results = results 
            else:
                st.warning("掃描失敗或無數據")
    
    if st.session_state.scan_results:
        scan_df = pd.DataFrame(st.session_state.scan_results)
        
        def highlight_score(val):
            if val >= 70: return 'background-color: #550000; color: #ffcccc; font-weight: bold'
            elif val <= 30: return 'background-color: #003300; color: #ccffcc; font-weight: bold'
            return ''
            
        def highlight_chip(val):
            if "🔴" in str(val): return 'color: #ff5555; font-weight: bold'
            elif "🟢" in str(val): return 'color: #55ff55; font-weight: bold'
            return ''

        st.markdown("👇 **點選表格中的任一列，即可在下方直接展開技術分析**")
        
        event = st.dataframe(
            scan_df.style.map(highlight_score, subset=['AI多方分'])\
                         .map(highlight_chip, subset=['籌碼動向'])\
                         .format({"現價": "{:.2f}", "乖離率%": "{:+.2f}%", "量能倍數": "{:.1f}x"}),
            use_container_width=True,
            height=500,
            on_select="rerun", 
            selection_mode="single-row",
            column_config={
                "RSI": st.column_config.NumberColumn(help="相對強弱指標。>70超買，<30超賣。"),
                "AI多方分": st.column_config.NumberColumn(help="AI綜合評分(0-100)，分數越高多頭越強。"),
                "乖離率%": st.column_config.NumberColumn(help="股價與月線的距離，正值過大易回檔。"),
                "籌碼動向": st.column_config.TextColumn(help="根據量價關係判斷是否有主力介入。"),
            }
        )
        
        if len(event.selection['rows']) > 0:
            selected_idx = event.selection['rows'][0]
            selected_row = scan_df.iloc[selected_idx]
            selected_code = selected_row['代號']
            selected_name = selected_row['名稱']
            
            st.session_state.focus_stock = selected_code
            
            st.markdown("---")
            st.markdown(f"## 🎯 深度鎖定：{selected_code} {selected_name}")
            t_ticker = get_ticker(selected_code, market_map)
            t_df = get_main_chart_data_v2(t_ticker, st.session_state.k_period)
            
            if not t_df.empty:
                # [Fix] 呼叫函式時加入 key_suffix="scan"
                render_technical_analysis_chart(t_df, selected_code, selected_name, key_suffix="scan")
                if st.button("❌ 關閉分析 (回到列表)", type="primary"):
                    st.rerun()
            else:
                st.error("無法讀取該股數據，請稍後再試。")

st.markdown("<br><br>", unsafe_allow_html=True)
st.markdown("""<div style='text-align:center; color:#555; font-size:0.8em;'>Powered by Streamlit & Python | V34.6 Marquee Pro</div>""", unsafe_allow_html=True)