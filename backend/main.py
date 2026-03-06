from fastapi import FastAPI
from pydantic import BaseModel
import yfinance as yf
import numpy as np
from datetime import datetime
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# need this or react blocks the request
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class OptionSimulationRequest(BaseModel):
    ticker_symbol: str
    expiration_date: str
    number_of_simulations: int = 20000


@app.post("/simulate")
def simulate_option_probability(request: OptionSimulationRequest):

    ticker = request.ticker_symbol.upper()
    exp_date = request.expiration_date
    n_sims = request.number_of_simulations

    stock = yf.Ticker(ticker)
    price_data = stock.history(period="1d")

    if price_data.empty:
        return {"error": "ticker not found"}

    spot = float(price_data["Close"].iloc[-1])

    exp_dt = datetime.strptime(exp_date, "%Y-%m-%d")
    days_left = (exp_dt - datetime.today()).days

    if days_left <= 0:
        return {"error": "expiration has to be in the future"}

    T = days_left / 365
    r = 0.05  # hardcoding risk free rate for now, can make this dynamic later

    try:
        chain = stock.option_chain(exp_date)
        calls = chain.calls
        puts = chain.puts
    except:
        return {"error": "couldn't get option chain, try a different date"}

    call_strikes = sorted(calls["strike"].values)
    put_strikes = sorted(puts["strike"].values)

    # find closest strike to current price = ATM
    atm = min(call_strikes, key=lambda x: abs(x - spot))

    # 7 ITM + ATM + 7 OTM
    call_itm = [k for k in call_strikes if k < atm]
    call_otm = [k for k in call_strikes if k > atm]
    selected_calls = sorted(call_itm[-7:] + [atm] + call_otm[:7], reverse=True)

    put_otm = [k for k in put_strikes if k < atm]
    put_itm = [k for k in put_strikes if k > atm]
    selected_puts = sorted(put_otm[-7:] + [atm] + put_itm[:7])

    puts_results = []
    calls_results = []

    for strike in selected_puts:
        row = puts[puts["strike"] == strike]
        if row.empty:
            continue

        premium = float(row["lastPrice"].values[0])
        iv = float(row["impliedVolatility"].values[0])

        # GBM monte carlo
        sim_prices = spot * np.exp(
            (r - 0.5 * iv**2) * T
            + iv * np.sqrt(T) * np.random.standard_normal(n_sims)
        )

        prob_itm = np.mean(sim_prices < strike)
        payoffs = np.maximum(strike - sim_prices, 0)
        avg_payoff = np.mean(payoffs)

        be = strike - premium
        prob_profit = np.mean(sim_prices < be)
        ev = avg_payoff - premium
        mispricing = ev / premium if premium > 0 else 0

        puts_results.append({
            "strike": round(strike, 2),
            "breakeven": round(be, 2),
            "itm": round(float(prob_itm), 4),
            "profit": round(float(prob_profit), 4),
            "ev": round(float(ev), 2),
            "mispricing_ratio": round(float(mispricing), 3),
        })

    for strike in selected_calls:
        row = calls[calls["strike"] == strike]
        if row.empty:
            continue

        premium = float(row["lastPrice"].values[0])
        iv = float(row["impliedVolatility"].values[0])

        sim_prices = spot * np.exp(
            (r - 0.5 * iv**2) * T
            + iv * np.sqrt(T) * np.random.standard_normal(n_sims)
        )

        prob_itm = np.mean(sim_prices > strike)
        payoffs = np.maximum(sim_prices - strike, 0)
        avg_payoff = np.mean(payoffs)

        be = strike + premium
        prob_profit = np.mean(sim_prices > be)
        ev = avg_payoff - premium
        mispricing = ev / premium if premium > 0 else 0

        calls_results.append({
            "strike": round(strike, 2),
            "breakeven": round(be, 2),
            "itm": round(float(prob_itm), 4),
            "profit": round(float(prob_profit), 4),
            "ev": round(float(ev), 2),
            "mispricing_ratio": round(float(mispricing), 3),
        })

    return {
        "ticker": ticker,
        "spot": round(spot, 2),
        "puts": puts_results,
        "calls": calls_results,
    }