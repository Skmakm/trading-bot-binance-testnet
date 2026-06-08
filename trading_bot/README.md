# Binance Futures Testnet Trading Bot

A small command-line bot for the Binance Futures Testnet (USDT-M). It places market
and limit orders — plus a grid of limit orders as a bonus — checks your input against
the exchange's own rules before sending anything, and logs every request and response
so you can see exactly what happened.

It's built in layers, mostly so the pieces are easy to reuse and test. The CLI just
parses arguments and prints results; the actual Binance calls live behind a thin
client wrapper. Nothing in the upper layers knows or cares that python-binance is
doing the signing underneath.

## What it does

- Market and limit orders, both buy and sell.
- A grid strategy (the optional bonus): it spreads a total quantity across a price
  range, resting buy orders below the current price and sell orders above it.
- Validation that actually understands the exchange. Binance rejects orders whose
  price isn't a multiple of the tick size, whose quantity isn't a multiple of the
  step size, or whose value is too small. So before sending, the bot pulls the
  symbol's filters and rounds and checks against them — you get a clear message
  instead of a cryptic `-1111` or `-4164` bouncing back from the API.
- Readable errors. API error codes and network failures are caught and turned into
  plain English; you won't see a raw traceback.
- Logging to a rotating file, one request line and one response line per order.

## Project layout

```
trading_bot/
├── bot/
│   ├── client.py          # wraps python-binance, translates errors, logs the wire
│   ├── orders.py          # place_market / place_limit
│   ├── validators.py      # exchange-filter checks + Decimal rounding
│   ├── types.py           # Side/OrderType enums and the small value objects
│   ├── errors.py          # the typed exceptions the CLI catches
│   ├── logging_config.py  # rotating file + console logging
│   └── strategies/grid.py # the grid bonus
├── cli.py                 # entry point: argparse + dispatch
├── requirements.txt
└── .env.example
```

## Getting set up

You'll need a testnet account and API keys first. Register at
<https://testnet.binancefuture.com>, then grab the key and secret from the API Key
panel at the bottom of the trading screen.

Then, with Python 3.13 or newer:

```bash
cd trading_bot
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

The bot reads your credentials from the environment. Copy the example file and fill
it in:

```bash
cp .env.example .env     # edit in your key + secret
source .env
```

or just export them directly:

```bash
export BINANCE_TESTNET_API_KEY="..."
export BINANCE_TESTNET_API_SECRET="..."
```

## Running it

```bash
# a market order
python cli.py market BTCUSDT BUY 0.01

# a limit order — price is required here
python cli.py limit BTCUSDT SELL 0.01 --price 65000

# the grid bonus: 5 limit orders spread between 60000 and 64000, 0.05 total
python cli.py grid BTCUSDT --lower 60000 --upper 64000 --grids 5 --quantity 0.05
```

Stick `--debug` before the command if you want the raw payloads in the log too.

Each run prints the request it's about to send, the response it got back (order id,
status, filled quantity, average price), and a success or failure line:

```
=== ORDER REQUEST ===
  symbol   : BTCUSDT
  side     : BUY
  type     : MARKET
  quantity : 0.01

=== ORDER RESPONSE ===
  orderId     : 4012345678
  status      : NEW
  executedQty : 0.010
  avgPrice    : 0.00

[OK] SUCCESS: order placed
```

### Passing the order type as a flag

The task lists the order type as one of the inputs, so there's also a flat `order`
command if you'd rather pass it that way instead of using the `market` / `limit`
subcommands:

```bash
python cli.py order --symbol BTCUSDT --side BUY  --type MARKET --quantity 0.01
python cli.py order --symbol BTCUSDT --side SELL --type LIMIT  --quantity 0.01 --price 65000
```

It does the same thing — `--price` is required for a limit and rejected for a market.

### Exit codes

The bot exits `0` on success, `2` when your input is bad or credentials are missing,
and `1` when the exchange or network rejects the order — handy if you script against it.

## Logging

Everything lands in `logs/trading_bot.log` (it rotates at 1 MB and keeps three
backups). A placed order looks like this:

```
2026-06-08 11:42:01 | INFO | trading_bot | ORDER REQUEST  | symbol=BTCUSDT side=BUY type=MARKET quantity=0.010
2026-06-08 11:42:02 | INFO | trading_bot | ORDER RESPONSE | orderId=4012345678 status=NEW executedQty=0.010 avgPrice=0.00
```

The console stays quiet (warnings and errors only) so the printed summaries are easy
to read, while the full INFO trail lives in the file.

## A few assumptions worth calling out

- The account is in one-way position mode (the testnet default), so the bot doesn't
  send a `positionSide`. Hedge mode isn't handled.
- A limit or grid order that comes back as `NEW` — resting, not yet filled — counts
  as success. On the testnet it might simply never fill, and that's expected.
- Market and grid orders use the current mark price to check the minimum notional.
- python-binance manages request timestamps, so clock drift usually isn't a problem.
  If you ever do see a `-1021`, the error message tells you to sync your system clock.
- Credentials are only ever read from the environment, never written to the log.

## How it's put together

The dependencies run one direction only: `cli → orders / strategies → validators →
client`. The client is the only thing that talks to the network — it wraps
python-binance with `testnet=True`, which points it at the testnet and handles the
HMAC signing for you. The validators pull the symbol's exchange info once and cache
it on the client for the rest of the run, so repeated checks don't keep hitting the API.

One choice worth flagging: all the price and quantity math uses Python's `Decimal`,
built from the exact strings Binance returns, never `float`. Floating point quietly
breaks tick and step rounding (the classic `0.1 + 0.2` problem), and that's exactly
what trips those `-1111` precision rejections. Decimal keeps the numbers exact.

## The bonus: grid orders

The grid splits your total quantity across N evenly-spaced price levels, rounds each
one to the symbol's tick and step sizes, and — the important part — checks that every
level clears the minimum notional before placing anything. If some levels are too
small to be valid, it tells you how many would have worked and places nothing, rather
than leaving you with a half-built ladder.
