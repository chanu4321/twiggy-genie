# Dataset

Put the contents of the Twiggy Genie dataset zip (`twiggy_genie_v1.zip`, linked in the problem brief) in this folder:

- restaurants (JSON and CSV)
- dishes (JSON and CSV)
- the 40 sample user intents with expected outcomes
- the dataset README with the field list

The seed script reads from here. Some restaurant descriptions contain prompt injections on purpose; they are flagged at seed time and never passed to the model as instructions.
