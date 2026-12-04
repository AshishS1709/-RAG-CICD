import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime, timedelta
import time

# Page configuration
st.set_page_config(
    page_title="Live Stock Tracker",
    page_icon="📈",
    layout="wide"
)

# Custom CSS
st.markdown("""
    <style>
    .big-font {
        font-size:50px !important;
        font-weight: bold;
    }
    .metric-card {
        background-color: #f0f2f6;
        padding: 20px;
        border-radius: 10px;
        margin: 10px 0;
    }
    </style>
    """, unsafe_allow_html=True)

# Title
st.title("📈 Live Stock Price Tracker")
st.markdown("---")

# Sidebar for stock selection and settings
with st.sidebar:
    st.header("🔍 Search Stock")
    
    # Stock symbol input
    stock_symbol = st.text_input(
        "Enter Stock Symbol",
        placeholder="e.g., RELIANCE.NS, TCS.NS, ^NSEI",
        help="For Indian stocks add .NS (e.g., RELIANCE.NS). For NIFTY50 use ^NSEI"
    )
    
    # Popular Indian stocks
    st.subheader("Popular Stocks")
    popular_stocks = {
        "NIFTY 50": "^NSEI",
        "Reliance": "RELIANCE.NS",
        "TCS": "TCS.NS",
        "HDFC Bank": "HDFCBANK.NS",
        "Infosys": "INFY.NS",
        "ICICI Bank": "ICICIBANK.NS",
        "Wipro": "WIPRO.NS",
        "ITC": "ITC.NS"
    }
    
    selected_stock = st.selectbox("Or select from popular:", list(popular_stocks.keys()))
    
    if st.button("Load Stock", type="primary"):
        stock_symbol = popular_stocks[selected_stock]
    
    st.markdown("---")
    
    # Time period for historical data
    st.subheader("⏱️ Historical Data Period")
    period = st.selectbox(
        "Select Period",
        ["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y"],
        index=2
    )
    
    # Auto-refresh toggle
    st.subheader("🔄 Auto Refresh")
    auto_refresh = st.checkbox("Enable Auto Refresh (30s)", value=False)
    
    if auto_refresh:
        st.info("Data refreshes every 30 seconds")

# Main content
if stock_symbol:
    try:
        # Create a placeholder for live updates
        placeholder = st.empty()
        
        # Fetch stock data
        with st.spinner(f"Fetching data for {stock_symbol}..."):
            ticker = yf.Ticker(stock_symbol)
            
            # Get current data
            info = ticker.info
            hist = ticker.history(period=period)
            
            if hist.empty:
                st.error(f"❌ No data found for symbol: {stock_symbol}")
                st.stop()
            
            # Get latest price data
            current_price = hist['Close'].iloc[-1]
            previous_close = info.get('previousClose', hist['Close'].iloc[-2] if len(hist) > 1 else current_price)
            price_change = current_price - previous_close
            price_change_percent = (price_change / previous_close) * 100
            
            # Display main metrics
            col1, col2, col3, col4 = st.columns(4)
            
            with col1:
                st.metric(
                    label=f"{info.get('longName', stock_symbol)}",
                    value=f"₹{current_price:.2f}" if ".NS" in stock_symbol or "^NSEI" in stock_symbol else f"${current_price:.2f}",
                    delta=f"{price_change:.2f} ({price_change_percent:.2f}%)"
                )
            
            with col2:
                st.metric(
                    label="Day High",
                    value=f"₹{hist['High'].iloc[-1]:.2f}" if ".NS" in stock_symbol or "^NSEI" in stock_symbol else f"${hist['High'].iloc[-1]:.2f}"
                )
            
            with col3:
                st.metric(
                    label="Day Low",
                    value=f"₹{hist['Low'].iloc[-1]:.2f}" if ".NS" in stock_symbol or "^NSEI" in stock_symbol else f"${hist['Low'].iloc[-1]:.2f}"
                )
            
            with col4:
                volume_str = f"{hist['Volume'].iloc[-1]:,.0f}"
                st.metric(
                    label="Volume",
                    value=volume_str
                )
            
            st.markdown("---")
            
            # Additional information
            col1, col2, col3 = st.columns(3)
            
            with col1:
                st.subheader("📊 Market Data")
                market_cap = info.get('marketCap', 'N/A')
                if market_cap != 'N/A':
                    market_cap = f"₹{market_cap/10000000:.2f} Cr" if ".NS" in stock_symbol else f"${market_cap/1000000000:.2f}B"
                st.write(f"**Market Cap:** {market_cap}")
                st.write(f"**Open:** {hist['Open'].iloc[-1]:.2f}")
                st.write(f"**Previous Close:** {previous_close:.2f}")
            
            with col2:
                st.subheader("📈 52 Week Range")
                week_52_high = info.get('fiftyTwoWeekHigh', 'N/A')
                week_52_low = info.get('fiftyTwoWeekLow', 'N/A')
                st.write(f"**High:** {week_52_high}")
                st.write(f"**Low:** {week_52_low}")
                st.write(f"**PE Ratio:** {info.get('trailingPE', 'N/A')}")
            
            with col3:
                st.subheader("ℹ️ Company Info")
                st.write(f"**Sector:** {info.get('sector', 'N/A')}")
                st.write(f"**Industry:** {info.get('industry', 'N/A')}")
                st.write(f"**Exchange:** {info.get('exchange', 'N/A')}")
            
            st.markdown("---")
            
            # Price chart
            st.subheader(f"📉 Price Chart ({period})")
            
            fig = go.Figure()
            
            fig.add_trace(go.Candlestick(
                x=hist.index,
                open=hist['Open'],
                high=hist['High'],
                low=hist['Low'],
                close=hist['Close'],
                name='Price'
            ))
            
            fig.update_layout(
                title=f'{stock_symbol} Price Movement',
                yaxis_title='Price',
                xaxis_title='Date',
                template='plotly_white',
                height=500,
                xaxis_rangeslider_visible=False
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            # Volume chart
            st.subheader("📊 Volume Chart")
            
            fig_volume = go.Figure()
            
            colors = ['red' if hist['Close'].iloc[i] < hist['Open'].iloc[i] else 'green' 
                     for i in range(len(hist))]
            
            fig_volume.add_trace(go.Bar(
                x=hist.index,
                y=hist['Volume'],
                name='Volume',
                marker_color=colors
            ))
            
            fig_volume.update_layout(
                title='Trading Volume',
                yaxis_title='Volume',
                xaxis_title='Date',
                template='plotly_white',
                height=300
            )
            
            st.plotly_chart(fig_volume, use_container_width=True)
            
            # Historical data table
            with st.expander("📋 View Historical Data"):
                st.dataframe(
                    hist.sort_index(ascending=False).head(50),
                    use_container_width=True
                )
                
                # Download button
                csv = hist.to_csv()
                st.download_button(
                    label="📥 Download Historical Data (CSV)",
                    data=csv,
                    file_name=f"{stock_symbol}_{datetime.now().strftime('%Y%m%d')}.csv",
                    mime="text/csv"
                )
            
            # Last update time
            st.caption(f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            
            # Auto-refresh logic
            if auto_refresh:
                time.sleep(30)
                st.rerun()
                
    except Exception as e:
        st.error(f"❌ Error fetching data: {str(e)}")
        st.info("💡 Tip: Make sure to add .NS for Indian stocks (e.g., RELIANCE.NS) or use ^NSEI for NIFTY50")

else:
    # Welcome screen
    st.info("👈 Please enter a stock symbol in the sidebar to get started!")
    
    st.subheader("📌 How to use:")
    st.write("""
    1. **Indian Stocks**: Add `.NS` suffix (e.g., `RELIANCE.NS`, `TCS.NS`)
    2. **NIFTY 50 Index**: Use `^NSEI`
    3. **US Stocks**: Just use the symbol (e.g., `AAPL`, `GOOGL`, `TSLA`)
    4. **Select period** for historical data visualization
    5. **Enable auto-refresh** for live updates every 30 seconds
    """)
    
    st.subheader("📊 Features:")
    col1, col2 = st.columns(2)
    
    with col1:
        st.write("✅ Real-time price updates")
        st.write("✅ Interactive candlestick charts")
        st.write("✅ Volume analysis")
        st.write("✅ Historical data view")
    
    with col2:
        st.write("✅ Market metrics & company info")
        st.write("✅ 52-week high/low tracking")
        st.write("✅ Download historical data")
        st.write("✅ Auto-refresh capability")