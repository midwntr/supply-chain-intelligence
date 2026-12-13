# Supply Chain Intelligence

A simulated retail intelligence platform: reproducible synthetic operations data, a validated incremental ETL, demand forecasts scored against a seasonal-naive baseline, stockout risk and reorder recommendations, what-if lead-time and demand scenarios, and an optional dashboard.

Everything here runs on generated data. It is a working baseline for the analysis pipeline, not a production planning system.

## Problem

A retailer has many SKUs spread across several warehouses, each replenished from a supplier with a variable lead time. Two questions matter every day:

- How much demand will each SKU/warehouse see next, and how wrong are our forecasts?
- Given current stock, lead time, and demand variability, what is the risk of a stockout, what should we reorder, and what happens if lead times stretch or demand spikes?

Answering those honestly requires clean data, a forecast that is measured against a dumb baseline, and an explicit model of uncertainty.

## Why

Most portfolio "inventory" demos jump straight to a dashboard. The interesting part is the chain behind it:

- the data is synthetic but reproducible, so every number can be regenerated from a seed
- the ETL validates records and quarantines bad ones instead of silently coercing them
- forecasts are compared to seasonal naive on a chronological split, not a random one
- stockout risk uses lead-time demand variance, not just average demand
- scenarios change lead time and demand and show the effect on risk, reorder quantity, and simulated fill rate

The result is small enough to read in an afternoon and complete enough to extend.

## Architecture

```text
seed + config
      |
      v
synthetic generator
  suppliers, warehouses, SKUs, purchase orders,
  daily sales with weekly + annual seasonality,
  lead-time variability, stockouts, injected bad rows
      |
      v
raw JSON files  (raw_*.json)
      |
      v
validated incremental ETL
  - checkpoint of processed record ids
  - normalized entities (suppliers, warehouses, SKUs, orders)
  - accept / quarantine with a quality report
      |
      +--------------------+---------------------+
      v                    v                     v
accepted daily sales   quality issues       normalized entities
      |                (missing values,     (referential checks)
      |                 negative sales)
      v
analytics
  - demand series per SKU/warehouse
  - forecasts: seasonal naive, moving average, exponential smoothing
  - chronological train/test split -> MAE, WAPE, RMSE
  - safety stock, reorder point, stockout probability
  - what-if scenarios + inventory simulation
      |
      v
JSON outputs  ->  FastAPI + static HTML dashboard (optional)
```

All state is stored as JSON files under `data/`. There is no server process in the core path; the dashboard is an optional viewer over the same JSON.

## Quickstart

The core and the tests use only the Python standard library. The dashboard needs the optional dependencies in `requirements.txt`.

```bash
python3 -m unittest discover -s tests -v
python3 evals/run_evals.py
python3 -m supply_chain.cli demo
```

The `demo` command generates data with seed 42, runs the ETL twice (the second run should process nothing new), scores the forecasts, and prints the highest-risk items.

Step by step:

```bash
python3 -m supply_chain.cli generate --seed 42 --days 365
python3 -m supply_chain.cli etl
python3 -m supply_chain.cli forecast --test-size 28
python3 -m supply_chain.cli risk --limit 5
python3 -m supply_chain.cli suppliers
python3 -m supply_chain.cli scenario --lead-time-mult 1.5 --demand-mult 1.2
```

Optional dashboard:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 -m supply_chain.cli serve
# open http://127.0.0.1:8000
```

The page filters inventory by SKU, warehouse, category, and minimum stockout risk, and shows a supplier comparison table.

## Data and ETL

The generator produces, for seed 42 and 365 days: 12 SKUs, 3 warehouses, 5 suppliers, and 13,140 daily sales rows across 36 SKU/warehouse series. Each series has a base demand, weekly seasonality, annual seasonality, a trend, occasional promotions, and a reorder-point inventory policy that produces real stockouts when demand outruns supply. Supplier lead times are drawn from a mean and standard deviation, so purchase orders show real delay variability.

Two kinds of bad rows are injected into sales: null `units_sold` (about 3%) and negative `units_sold` (about 0.5%). The ETL:

- validates dates, integer ids, referential integrity, and non-negative units
- appends accepted rows to `sales.json`
- writes rejected rows to `quality_issues.json` with a code and detail
- records processed record ids in `checkpoint.json` so a re-run is incremental

Running the ETL a second time on the same raw data accepts 0 new rows and skips all 13,140 as already processed. A `--full` reload clears the accepted set and rebuilds it.

## Results

These numbers come from `python3 evals/run_evals.py` on seed 42, 365 days, with the last 28 days held out per series (1,008 test points pooled). They are measurements of this synthetic dataset, not evidence of real-world accuracy.

ETL:

```text
raw sales records: 13,140
accepted:          12,696
rejected:             444   (382 missing units, 62 negative units)
second ETL run:    0 accepted, 13,140 duplicates skipped
```

Forecasts, one-step-ahead on the chronological test split:

```text
method                        MAE      WAPE     RMSE
seasonal_naive (baseline)     3.9524   0.2264   5.9585
moving_average (7)            2.9412   0.1684   4.3539
simple_exponential_smoothing  2.9752   0.1704   4.3966
```

On this dataset the moving average and exponential smoothing both beat seasonal naive on WAPE by roughly 25% relative. That is a property of this generator (smooth weekly seasonality plus noise), not a general claim.

Stockout simulation for the highest-risk series, 90 days, baseline policy:

```text
                         stockout days   fill rate   lost units
baseline lead time              0          1.000         0
1.5x lead time / std            16          0.843        97
```

What-if on the same item (lead time 1.5x, demand 1.2x):

```text
                    reorder point   safety stock   recommended qty
baseline                 180.40          17.99            133
scenario                 322.80          30.47            285
```

The scenario simulation shows fill rate dropping from 1.000 to 0.744 as lead time and demand both increase. These are simulated consequences under stated assumptions, not measured savings or losses.

## Eval gate

`evals/run_evals.py` regenerates data from a fixed seed, runs the ETL twice, scores the forecasts, simulates stockouts, and exits non-zero unless all of these hold:

- forecast metrics are finite
- the seasonal-naive baseline WAPE is below 0.9 (the data is forecastable)
- the best of moving average / exponential smoothing is not more than 10% worse than the baseline
- missing-value and negative-sales rows are detected
- the second ETL run is idempotent
- the stockout simulation returns a valid fill rate
- supplier comparison is populated

The thresholds are regression guards, not quality targets.

## Assumptions

- Daily demand has additive weekly and annual seasonality plus noise; there are no price, promotion, or competitor effects in the forecast model.
- Lead time is normally distributed around the supplier mean and independent of demand.
- Unmet demand is lost (lost sales), not backordered.
- Lead-time demand is approximated as normal, with mean `demand_mean * lead_time` and variance `lead_time * demand_std^2 + demand_mean^2 * lead_time_std^2`.
- Service level is 95% (`z = 1.65`) and the review period is 7 days.
- Each SKU has a single supplier; warehouses are independent single-echelon nodes.
- Negative sales are treated as data-entry errors, not returns.

## Limitations and next steps

- The data is synthetic. Seasonal shapes, noise, and stockout dynamics are chosen, not observed.
- The normal approximation for lead-time demand is weak for intermittent or very low-volume SKUs; a negative-binomial or bootstrap approach would be better.
- Forecasts are evaluated one step ahead. A rolling multi-step evaluation would be more honest for planning horizons.
- There is no cost model, so reorder quantities are a service-level target, not an economic optimum (no EOQ or newsvendor tradeoff).
- Inventory is single-echelon; multi-warehouse allocation and transfers are out of scope.
- The API has no authentication and the dashboard is read-only; both would need hardening before any shared deployment.
- Natural extensions: promotion-aware features, per-SKU service levels, supplier reliability feeding the lead-time distribution, and a proper backtesting harness.
