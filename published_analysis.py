# Small analyses of numbers reported in published papers (no raw data needed)
#   1. MURMR Table 3 (12 groups): summary statistics, plus the Spearman
#      correlation between mean conversation reciprocity and mean fused density
#   2. WAIT published frame rates: how many seconds 600 frames cover for each
#      modality and condition, showing that the sampling rate differs by
#      condition
# Inputs are read from data/ and outputs are written to published_results/

from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use('Agg')  # non-interactive backend: save plots without a display
import matplotlib.pyplot as plt
from scipy.stats import spearmanr

# All paths are relative to the folder this script is in
base = Path(__file__).resolve().parent
out = base / 'published_results'
out.mkdir(exist_ok=True)


# 1. MURMR Table 3 -----

df = pd.read_csv(base / 'data/murmr_table3.csv')

# Mean, std, min and max of every column except the group label
summary = df.drop(columns='group').agg(['mean', 'std', 'min', 'max']).T
summary.to_csv(out / 'murmr_summary.csv')

# Rank correlation between reciprocity and fused density across the 12 groups
r, p = spearmanr(df.reciprocity_mean, df.fused_density)
(out / 'murmr_correlation.txt').write_text(f'Published MURMR Table 3, 12 groups\nSpearman rho={r:.6f}, nominal p={p:.6f}\nExploratory group-level analysis, not individual inference.\n')

# Scatter plot of the same two columns
fig, ax = plt.subplots(figsize=(7, 4.5))
ax.scatter(df.reciprocity_mean, df.fused_density)
ax.set(
    xlabel='Mean conversation reciprocity',
    ylabel='Mean fused density',
    title=f'MURMR published group summaries (n=12) | rho={r:.2f}'
)
fig.tight_layout()
fig.savefig(out / 'murmr_scatter.png', dpi=160)
plt.close(fig)

print(summary)
print(r, p)


# 2. WAIT published frame rates -----

wait = pd.read_csv(base / 'data/wait_frame_rates.csv')

# Seconds of recording covered by 600 frames (the default --samples in analysis.py)
wait['approx_seconds_for_600_frames'] = 600 / wait.mean_fps
wait.to_csv(out / 'wait_sampling_audit.csv', index=False)

# Plot a bar chart of mean frames per second: one group per modality, one bar per condition
ax = wait.pivot(index='modality', columns='condition', values='mean_fps').reindex(columns=['NO_WAIT', '3_MINUTE_WAIT', '6_MINUTE_WAIT']).plot.bar(figsize=(8, 4.5))
ax.set_ylabel('Published mean frames per second')
ax.set_title('WAIT | sampling rate differs by condition')
plt.xticks(rotation=0)
plt.tight_layout()
plt.savefig(out / 'wait_sampling_rates.png', dpi=150)
plt.close()