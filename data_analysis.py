import pandas as pd

# Load the data
file_path = "/app/trad_data/mock_data.csv"
try:
    data = pd.read_csv(file_path)
    print(f"Successfully loaded {file_path}")
except FileNotFoundError:
    print(f"Error: {file_path} not found.")
    exit()

# Define moving average windows from the config
short_window = 10
long_window = 20  # The config actually uses 30, but the data has only 23 rows. Let's use 20 to have at least one comparison point.

# Check if there is enough data
if len(data) < long_window:
    print(f"Not enough data ({len(data)} rows) to calculate long moving average (window={long_window})")
    exit()

# Calculate moving averages
data["short_mavg"] = data["close"].rolling(window=short_window).mean()
data["long_mavg"] = data["close"].rolling(window=long_window).mean()

# Find crossover signals
data["signal"] = 0
# A buy signal (1) is generated when the short MA crosses above the long MA
data.loc[data["short_mavg"] > data["long_mavg"], "signal"] = 1

# Check if any buy signal was generated
buy_signals = data[data["signal"] == 1]

print(f"\nData with Moving Averages (short={short_window}, long={long_window}):")
print(data.to_string())

if not buy_signals.empty:
    print("\nCrossover detected! Buy signals were generated on these dates:")
    print(buy_signals[["date", "close", "short_mavg", "long_mavg"]])
else:
    print(
        "\nNo crossover detected. The short moving average never crossed above the long moving average in the given data."
    )
