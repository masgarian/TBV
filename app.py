# -*- coding: utf-8 -*-
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from urllib.parse import quote

import jdatetime
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

API = "https://cdn.tsetmc.com/api"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    "Origin": "https://www.tsetmc.com",
    "Referer": "https://www.tsetmc.com/",
}

st.set_page_config(page_title="OrderLens | تحلیل دفتر سفارشات", page_icon="📊", layout="wide")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Vazirmatn:wght@300;400;500;600;700;800&display=swap');
html,body,[class*="css"]{font-family:'Vazirmatn',sans-serif}
.block-container{max-width:1450px;padding-top:1.5rem}
[data-testid="stMetric"]{background:rgba(35,145,170,.08);border:1px solid rgba(120,150,180,.2);padding:15px;border-radius:15px}
.hero{padding:25px 28px;border-radius:19px;margin-bottom:18px;background:linear-gradient(120deg,#10243a,#164b65,#087b80);color:white}
.hero h1{font-size:1.8rem;margin:0 0 7px}.hero p{margin:0;color:#d9e9f1}
</style>
""", unsafe_allow_html=True)
st.markdown('<div class="hero" dir="rtl"><h1>📊 OrderLens | تحلیل دفتر سفارشات</h1><p>تحلیل تاریخی حجم، قیمت و تعداد سفارش‌ها در بهترین مظنه خرید و فروش با داده‌های TSETMC</p></div>', unsafe_allow_html=True)

def get_api(path):
    r = requests.get(f"{API}/{path.lstrip('/')}", headers=HEADERS, timeout=35)
    r.raise_for_status()
    try:
        return r.json()
    except ValueError as e:
        raise RuntimeError("پاسخ TSETMC به‌صورت JSON نبود؛ احتمال محدودیت دسترسی IP وجود دارد.") from e

@st.cache_data(ttl=3600, show_spinner=False)
def search_symbol(symbol):
    return get_api(f"Instrument/GetInstrumentSearch/{quote(symbol)}").get("instrumentSearch", [])

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_history(ins_code, date):
    return get_api(f"BestLimits/{ins_code}/{date}").get("bestLimitsHistory", [])

def to_gregorian(jdate):
    p = jdate.strip().replace("-", "/").split("/")
    if len(p) != 3:
        raise ValueError("تاریخ را به شکل ۱۴۰۵/۰۹/۱۱ وارد کنید.")
    y,m,d = map(int,p)
    return jdatetime.date(y,m,d).togregorian().strftime("%Y%m%d")

def htime(v):
    s=f"{int(v):06d}"
    h,m,sec=int(s[:2]),int(s[2:4]),int(s[4:])
    if h>23 or m>59 or sec>59: raise ValueError(f"زمان نامعتبر در داده: {v}")
    return f"{h:02}:{m:02}:{sec:02}"

def rebuild(rows, date):
    if not rows: raise ValueError("برای این نماد و تاریخ، داده تاریخی سفارشات دریافت نشد.")
    needed={"hEven","number","zOrdMeDem","pMeDem","qTitMeDem","zOrdMeOf","pMeOf","qTitMeOf"}
    missing=needed-set(rows[0])
    if missing: raise ValueError("ساختار API تغییر کرده است؛ فیلدهای ناموجود: "+", ".join(sorted(missing)))
    rows=sorted(rows,key=lambda x:(int(x["hEven"]),int(x["number"])))
    previous={"buy_rows":[],"sell_rows":[]}
    states={}
    for row in rows:
        t=int(row["hEven"]); idx=int(row["number"])-1
        if not 0<=idx<5: continue
        if t not in states: states[t]=deepcopy(previous)
        state=states[t]
        while len(state["buy_rows"])<=idx: state["buy_rows"].append(None)
        while len(state["sell_rows"])<=idx: state["sell_rows"].append(None)
        tm=htime(t)
        state["buy_rows"][idx]={"time":tm,"price":row["pMeDem"],"volume":row["qTitMeDem"],"count":row["zOrdMeDem"]}
        state["sell_rows"][idx]={"time":tm,"price":row["pMeOf"],"volume":row["qTitMeOf"],"count":row["zOrdMeOf"]}
        previous=state
    out=[]
    for t,state in sorted(states.items()):
        buy=state["buy_rows"][0] if state["buy_rows"] else None
        sell=state["sell_rows"][0] if state["sell_rows"] else None
        if buy is None: continue
        tm=htime(t)
        out.append({
            "زمان":tm,
            "datetime":datetime.strptime(date+" "+tm,"%Y%m%d %H:%M:%S"),
            "قیمت بهترین خرید":pd.to_numeric(buy["price"],errors="coerce"),
            "حجم بهترین خرید":pd.to_numeric(buy["volume"],errors="coerce"),
            "تعداد سفارش خرید":pd.to_numeric(buy["count"],errors="coerce"),
            "قیمت بهترین فروش":pd.to_numeric(sell["price"],errors="coerce") if sell else None,
            "حجم بهترین فروش":pd.to_numeric(sell["volume"],errors="coerce") if sell else None,
            "تعداد سفارش فروش":pd.to_numeric(sell["count"],errors="coerce") if sell else None,
        })
    df=pd.DataFrame(out)
    if df.empty: raise ValueError("هیچ وضعیت قابل ترسیمی برای سطح اول دفتر سفارش بازسازی نشد.")
    return df.sort_values("datetime").drop_duplicates("datetime",keep="last").reset_index(drop=True)

def fmt(x):
    try:return f"{float(x):,.0f}"
    except (ValueError,TypeError):return "—"

with st.sidebar:
    st.markdown("### تنظیمات تحلیل")
    symbol=st.text_input("نماد", "رهیاب")
    jdate=st.text_input("تاریخ شمسی", "1405/09/11", help="فرمت: سال/ماه/روز")
    run=st.button("دریافت و رسم نمودار",type="primary",use_container_width=True)
    st.divider()
    st.caption("منبع: API عمومی TSETMC")
    st.caption("روش: بازسازی رویدادمحور وضعیت پنج سطح سفارش")
    st.caption("این ابزار رسمی TSETMC نیست.")

if "result" not in st.session_state: st.session_state.result=None
if run:
    try:
        gdate=to_gregorian(jdate)
        with st.spinner("در حال دریافت اطلاعات از TSETMC و بازسازی دفتر سفارشات..."):
            matches=search_symbol(symbol)
            exact=[x for x in matches if str(x.get("lVal18AFC","")).strip()==symbol.strip()]
            if not exact:
                choices="\n".join(f"• {x.get('lVal18AFC')} — {x.get('lVal30')}" for x in matches[:8])
                raise ValueError("نماد دقیق پیدا نشد.\n"+(choices or "نتیجه‌ای از جستجو دریافت نشد."))
            selected=exact[0]
            raw=fetch_history(str(selected["insCode"]),gdate)
            df=rebuild(raw,gdate)
            st.session_state.result={"df":df,"symbol":symbol,"name":selected.get("lVal30",symbol),
                "ins":str(selected["insCode"]),"date":jdate,"raw_count":len(raw)}
    except requests.exceptions.RequestException as e:
        st.error(f"خطای ارتباط با TSETMC: {e}")
        st.warning("ممکن است IP سرور میزبان توسط TSETMC محدود شده باشد؛ این موضوع در برخی سرورهای خارج از ایران محتمل است.")
    except Exception as e: st.error(str(e))

res=st.session_state.result
if res:
    df=res["df"]
    st.markdown(f"### {res['symbol']} — {res['name']}  ·  {res['date']}")
    st.caption(f"شناسه معاملاتی: {res['ins']}  |  رکورد خام: {res['raw_count']:,}  |  نقاط بازسازی‌شده: {len(df):,}")
    a,b,c,d=st.columns(4)
    a.metric("بیشترین حجم بهترین خرید",fmt(df["حجم بهترین خرید"].max())+" سهم")
    b.metric("آخرین حجم بهترین خرید",fmt(df.iloc[-1]["حجم بهترین خرید"])+" سهم")
    c.metric("قیمت بهترین خرید در آخرین رکورد",fmt(df.iloc[-1]["قیمت بهترین خرید"]))
    d.metric("تعداد سفارش در آخرین رکورد",fmt(df.iloc[-1]["تعداد سفارش خرید"]))
    st.markdown("#### تغییرات حجم بهترین دستور خرید")
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=df["datetime"],y=df["حجم بهترین خرید"],mode="lines",
        line=dict(color="#18aaa3",width=2.5,shape="hv"),fill="tozeroy",
        fillcolor="rgba(24,170,163,.10)",name="حجم بهترین خرید",
        hovertemplate="زمان: %{x|%H:%M:%S}<br>حجم: %{y:,.0f} سهم<extra></extra>"))
    fig.update_layout(template="plotly_dark",height=470,hovermode="x unified",
        margin=dict(l=20,r=20,t=20,b=20),xaxis_title="زمان",yaxis_title="حجم (سهم)",
        font=dict(family="Vazirmatn"),yaxis_tickformat=",.0f")
    st.plotly_chart(fig,use_container_width=True)
    st.markdown("#### جدول تاریخچه")
    cols=["زمان","قیمت بهترین خرید","حجم بهترین خرید","تعداد سفارش خرید",
          "قیمت بهترین فروش","حجم بهترین فروش","تعداد سفارش فروش"]
    st.dataframe(df[cols],use_container_width=True,hide_index=True)
    st.download_button("⬇️ دانلود CSV",df[cols].to_csv(index=False).encode("utf-8-sig"),
        file_name=f"{res['symbol']}_{res['date'].replace('/','-')}_orderbook.csv",mime="text/csv")
    st.caption("داده‌ها به کامل بودن API وابسته‌اند. خروجی را پیش از استفاده معاملاتی با تابلوی رسمی تطبیق دهید.")
else:
    st.markdown('<div dir="rtl" style="padding:30px;border:1px dashed #8295a8;border-radius:18px;text-align:center"><div style="font-size:2.5rem">📈</div><h3>نماد و تاریخ را انتخاب کنید</h3><p>به‌صورت پیش‌فرض رهیاب در ۱۱ آذر ۱۴۰۵ انتخاب شده است.</p></div>',unsafe_allow_html=True)

st.markdown("---")
st.caption("OrderLens · ابزار مستقل آزمایشی · بدون وابستگی یا تأیید رسمی TSETMC")
