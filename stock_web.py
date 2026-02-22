#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
股票实时监控 Web服务
基于AKSHARE + Flask，实现from网页访问
"""

from flask import Flask, jsonify, render_template_string
import akshare as ak
import pandas as pd
import numpy as np
from datetime import datetime, time
import threading
import time
import json

# ============================================
# 配置部分
# ============================================

app = Flask(__name__)

# 监控的股票列表
STOCKS = [
    {"code": "601360", "name": "三六零", "strategy": "顶底分型"},
    {"code": "002709", "name": "天际股份", "strategy": "板块轮动"},
    {"code": "603191", "name": "望变电气", "strategy": "均线回踩"},
]

# 缓存数据
stock_cache = {
    "data": [],
    "last_update": "",
    "market_status": "休市"
}

# 缓存锁
cache_lock = threading.Lock()

# ============================================
# MACD计算函数
# ============================================

def calculate_macd(df):
    """计算MACD指标"""
    if df is None or len(df) < 2:
        return 0, 0, "neutral", "数据不足", "➡️"
    
    try:
        close = df['close']
        ema_fast = close.ewm(span=12, adjust=False).mean()
        ema_slow = close.ewm(span=26, adjust=False).mean()
        
        dif = ema_fast - ema_slow
        dea = dif.ewm(span=9, adjust=False).mean()
        
        current_dif = dif.iloc[-1]
        current_dea = dea.iloc[-1]
        prev_dif = dif.iloc[-2] if len(dif) > 1 else current_dif
        prev_dea = dea.iloc[-2] if len(dea) > 1 else current_dea
        
        # 判断信号
        if prev_dif <= prev_dea and current_dif > current_dea:
            if current_dif > 0:
                return current_dif, current_dea, "golden", "MACD金叉 - 买入信号", "⬆️"
            else:
                return current_dif, current_dea, "buy", "MACD反弹 - 轻仓参与", "📈"
        elif prev_dif >= prev_dea and current_dif < current_dea:
            if current_dif < 0:
                return current_dif, current_dea, "sell", "MACD死叉 - 卖出信号", "⬇️"
            else:
                return current_dif, current_dea, "sell", "MACD转弱 - 注意风险", "⚠️"
        elif current_dif > 0 and current_dea > 0:
            return current_dif, current_dea, "buy", "MACD多头 - 持有", "📈"
        elif current_dif < 0 and current_dea < 0:
            return current_dif, current_dea, "neutral", "MACD弱势 - 观望", "➡️"
        else:
            return current_dif, current_dea, "neutral", "MACD无明确信号", "➡️"
    except Exception as e:
        print(f"MACD计算错误: {e}")
        return 0, 0, "neutral", "计算错误", "❓"

# ============================================
# 数据获取函数
# ============================================

def get_stock_data(symbol):
    """获取单只股票数据"""
    try:
        # 获取实时行情
        df = ak.stock_zh_a_spot_em()
        stock_data = df[df['代码'] == symbol]
        
        if stock_data.empty:
            return None
        
        price = float(stock_data['最新价'].values[0])
        change = float(stock_data['涨跌幅'].values[0])
        volume = float(stock_data['成交量'].values[0])
        
        # 获取分时数据计算MACD
        try:
            minute_df = ak.stock_zh_a_minute(symbol=symbol, period='5', adjust='qfq')
        except:
            minute_df = None
        
        dif, dea, signal_type, signal_name, signal_icon = calculate_macd(minute_df)
        
        return {
            'price': price,
            'change': change,
            'volume': volume,
            'macd': {
                'dif': round(dif, 4),
                'dea': round(dea, 4),
                'signal_type': signal_type,
                'signal_name': signal_name,
                'signal_icon': signal_icon
            }
        }
    except Exception as e:
        print(f"获取{symbol}数据失败: {e}")
        return None

def check_trading_time():
    """检查是否在交易时间"""
    now = datetime.now()
    current_time = now.time()
    
    morning_start = time(9, 30)
    morning_end = time(11, 30)
    afternoon_start = time(13, 0)
    afternoon_end = time(15, 0)
    
    is_weekday = now.weekday() < 5
    
    if is_weekday:
        if (morning_start <= current_time <= morning_end) or \
           (afternoon_start <= current_time <= afternoon_end):
            return True
    
    return False

def update_data():
    """后台更新数据"""
    while True:
        try:
            market_open = check_trading_time()
            status = "开盘中" if market_open else "已休市"
            
            data_list = []
            for stock in STOCKS:
                stock_info = {
                    'code': stock['code'],
                    'name': stock['name'],
                    'strategy': stock['strategy']
                }
                
                data = get_stock_data(stock['code'])
                if data:
                    stock_info.update(data)
                else:
                    stock_info['price'] = 0
                    stock_info['change'] = 0
                    stock_info['volume'] = 0
                    stock_info['macd'] = {
                        'signal_type': 'neutral',
                        'signal_name': '数据获取失败',
                        'signal_icon': '❓'
                    }
                
                data_list.append(stock_info)
                time.sleep(0.5)  # 避免请求过快
            
            with cache_lock:
                stock_cache['data'] = data_list
                stock_cache['last_update'] = datetime.now().strftime("%H:%M:%S")
                stock_cache['market_status'] = status
            
        except Exception as e:
            print(f"更新数据错误: {e}")
        
        time.sleep(5)  # 5秒刷新一次

# ============================================
# Flask路由
# ============================================

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>股票实时监控</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        :root {
            --bg-primary: #0f172a;
            --bg-card: #1e293b;
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --color-up: #ef4444;
            --color-down: #22c55e;
            --color-gold: #f59e0b;
            --color-blue: #3b82f6;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            min-height: 100vh;
            padding: 20px;
        }
        .header {
            text-align: center;
            margin-bottom: 20px;
            padding: 15px;
            background: var(--bg-card);
            border-radius: 12px;
        }
        .header h1 { font-size: 1.5rem; margin-bottom: 8px; }
        .market-status {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 0.85rem;
            background: rgba(59, 130, 246, 0.2);
        }
        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--color-down);
        }
        .status-dot.open { background: var(--color-up); animation: pulse 2s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }
        .last-update { color: var(--text-secondary); font-size: 0.8rem; margin-top: 8px; }
        .stocks-container {
display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 16px;
            max-width: 1200px;
            margin: 0 auto;
        }
        .stock-card {
            background: var(--bg-card);
            border-radius: 16px;
            padding: 20px;
        }
        .stock-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 12px;
        }
        .stock-name { font-size: 1.1rem; font-weight: 600; }
        .stock-code { color: var(--text-secondary); font-size: 0.85rem; }
        .stock-price { text-align: right; }
        .price { font-size: 1.8rem; font-weight: 700; }
        .change-badge {
            display: inline-flex;
            padding: 4px 10px;
            border-radius: 8px;
            font-size: 0.9rem;
            font-weight: 600;
            margin-top: 4px;
        }
        .change-badge.up { background: rgba(239, 68, 68, 0.2); color: var(--color-up); }
        .change-badge.down { background: rgba(34, 197, 94, 0.2); color: var(--color-down); }
        .macd-section { margin-top: 16px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.1); }
        .macd-label { font-size: 0.85rem; color: var(--text-secondary); margin-bottom: 8px; }
        .macd-status {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 12px;
            border-radius: 10px;
            font-weight: 600;
        }
        .macd-status.golden { background: rgba(245, 158, 11, 0.15); color: var(--color-gold); border: 1px solid rgba(245, 158, 11, 0.3); }
        .macd-status.buy { background: rgba(34, 197, 94, 0.15); color: var(--color-down); border: 1px solid rgba(34, 197, 94, 0.3); }
        .macd-status.sell { background: rgba(239, 68, 68, 0.15); color: var(--color-up); border: 1px solid rgba(239, 68, 68, 0.3); }
        .macd-status.neutral { background: rgba(148, 163, 184, 0.15); color: var(--text-secondary); border: 1px solid rgba(148, 163, 184, 0.3); }
        .macd-values { display: flex; gap: 16px; margin-top: 8px; font-size: 0.8rem; color: var(--text-secondary); }
        .strategy-tag { display: inline-block; padding: 3px 8px; border-radius: 4px; font-size: 0.7rem; margin-left: 8px; background: rgba(59, 130, 246, 0.2); color: var(--color-blue); }
        @media (max-width: 480px) {
            body { padding: 12px; }
            .stocks-container { grid-template-columns: 1fr; }
            .price { font-size: 1.5rem; }
        }
    </style>
</head>
<body>
    <div class="header">
        <h1>📈 股票实时监控</h1>
        <div class="market-status">
            <span class="status-dot" id="statusDot"></span>
            <span id="marketStatus">{{ market_status }}</span>
        </div>
        <div class="last-update">最后更新: <span id="lastUpdate">{{ last_update }}</span></div>
    </div>
    <div class="stocks-container" id="stocksContainer">
        {% for stock in stocks %}
        <div class="stock-card">
            <div class="stock-header">
                <div>
                    <div class="stock-name">{{ stock.name }} <span class="strategy-tag">{{ stock.strategy }}</span></div>
                    <div class="stock-code">{{ stock.code }}</div>
                </div>
                <div class="stock-price">
                    <div class="price">¥{{ "%.2f"|format(stock.price) }}</div>
                    <div class="change-badge {{ 'up' if stock.change >= 0 else 'down' }}">
                        {{ '▲' if stock.change >= 0 else '▼' }} {{ "%.2f"|format(stock.change|abs) }}%
                    </div>
                </div>
            </div>
            <div class="macd-section">
                <div class="macd-label">MACD指标</div>
                <div class="macd-status {{ stock.macd.signal_type }}">
                    <span>{{ stock.macd.signal_icon }}</span>
                    <span>{{ stock.macd.signal_name }}</span>
                </div>
                <div class="macd-values">
                    <span>DIF: {{ "%.4f"|format(stock.macd.dif) }}</span>
                    <span>DEA: {{ "%.4f"|format(stock.macd.dea) }}</span>
                </div>
            </div>
        </div>
        {% endfor %}
    </div>
    <script>
        function updateData() {
            fetch('/api/data')
                .then(response => response.json())
                .then(data => {
                    document.getElementById('lastUpdate').textContent = data.last_update;
                    document.getElementById('marketStatus').textContent = data.market_status;
                    document.getElementById('statusDot').className = data.market_status === '开盘中' ? 'status-dot open' : 'status-dot';
                })
                .catch(err => console.error('Error:', err));
        }
        // 每3秒刷新一次
        setInterval(updateData, 3000);
        // 页面可见时立即刷新
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) updateData();
        });
    </script>
</body>
</html>
"""

@app.route('/')
def index():
    """主页"""
    with cache_lock:
        return render_template_string(
            HTML_TEMPLATE,
            stocks=stock_cache['data'],
            last_update=stock_cache['last_update'],
            market_status=stock_cache['market_status']
        )

@app.route('/api/data')
def api_data():
    """API接口"""
    with cache_lock:
        return jsonify(stock_cache)

@app.route('/api/stocks')
def api_stocks():
    """股票数据API"""
    with cache_lock:
        return jsonify({
            'stocks': stock_cache['data'],
            'last_update': stock_cache['last_update'],
            'market_status': stock_cache['market_status']
        })

# ============================================
# 主程序
# ============================================

if __name__ == "__main__":
    # 启动后台数据更新线程
    update_thread = threading.Thread(target=update_data, daemon=True)
    update_thread.start()
    
    print("="*60)
    print("  股票监控 Web服务 启动成功!")
    print("  访问地址: http://localhost:5000")
    print("="*60)
    
    # 启动Flask服务
    app.run(host='0.0.0.0', port=5000, debug=False)
