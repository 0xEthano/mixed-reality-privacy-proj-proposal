# Privacy/Behavior Analysis in Mixed Reality

**Ethan O'Connor and Avaneesh Mallela**

This project is about the offline analysis of the public "WAIT" VR dataset: it has data about the head and hand pose, gaze hit positions, condition inference, aggregate session linkability, and coordinate-precision tradeoffs. You do not need a headset or Unity installation, and new participant collection is not necessary.

## Setup

1. Download [WAIT](ht78tps://github.com/AshutoshShivakumar/vr-queue-waiting-dataset/archive/refs/heads/main.zip). It should contain `VRData` and `TreatmentResponses`. Keep the dataset outside of this repo
2. Install Python 3.11 to 3.12 (newer versions may be incompatible), then run

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python wait_analysis.py --data "path/to/vr-queue-waiting-dataset-main" --out wait_results
```

Make sure to replace the path to the actual path to the dataset. If you want to look at the WAIT dataset, use `wait_analysis.py` because the raw data is setup in a way that WAIT can use. For any other datasets like research papers, `python published_analysis.py` would work well, and `analysis.py` would allow you to tinker with the machine learning functions and test the program with simulated data.

## Results

The results were tested on WAIT commit `9048e5e2a01d843bc2225b2db8de65189f30d423`. 34 of 36 participants had all three of the usable 10-second windows. Two of the participants had issues with failed time coverage checks so their data was excluded from analysis. We lined up the sensor data on a shared timeline of 10 samples/second. Each individual datastream starts at the first good reading, and all datastreams are of the same length. We split the participants into 5 groups, trained on four of them and left one out for testing. This let us check 2 things, whether it can tell which waiting situation they are in, and if it can tell if 2 sessions are from the same person. (No data that corresponds to any participant is saved, including for example movement data and participant IDs)

- `wait_results/metrics.csv`: 16 modality/precision comparisons.
- `wait_results/data_audit.json`: coverage and preprocessing audit.
- `wait_results/paired_behavior.csv`: repeated-measures descriptive/statistical results.
- `wait_results/*.png`: aggregate plots.
- `REPORT.md`: research report with interpretation and limitations.

When testing if a person's waiting scenario (0, 3, or 6 minutes) was guessable based on gaze hit positions, 78.43% balanced accuracy was achieved. When combining sensor data, correct linking to other sessions was 0.5931, so slightly better than chance at 0.5. Rounding reduced combined classification accuracy to 69.61% but linkability only to 0.5860. Due to the relatively small dataset used, these results are not evidence of either identity recovery or guaranteed privacy.

## Notes

WAIT is limited to hand pose for hand data, it doesn't contain fingerjoint or specific gesture data. Gaze hit movement is a combination of head and eye movement, it is not specific eye angular velocity. Some of the waiting scenes given were different in context and the size of the queue ahead. No anonymity guarantee, raw participant data is not included. Rounding was also not tested on real users, so usability could be effected
