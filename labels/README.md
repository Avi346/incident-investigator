# How to label `claims_to_label.csv`

Each row is one claim an agent made, with the real numbers behind the evidence it cited.
Fill in the `label` column with one word:

- `supported`: the evidence clearly shows what the claim says, for that service, starting at or after minute 0.
- `partly`: some of it is shown (for example one of two cited ids is fine), or the claim overstates it.
- `unsupported`: the evidence does not show the claim.

How to read the numbers:
- Minute 0 is the alert. `onset_minute` is the first minute the value was unusual; below 0 means it started before the alert.
- `peak_z` is how unusual it got: 3 or more (or -3 or less) is a real change; the sign is the direction.
- For logs, `ratio` is the rate during the incident divided by before: 2 or more is a real rise, 0.5 or less a real drop.
- A claim must give a reason to suspect its service; a true statement that something looked normal is `unsupported`.
- "Consistent with ..." or "caused by ..." parts count: if the claim blames another service, the two must plausibly be connected.

Use `note` for anything unclear. Do not look at the rule or judge verdicts while labelling.
