# Dataset

The Twiggy Genie dataset (`twiggy_genie_v1.zip`, linked in the problem brief). The zip is kept as uploaded; its JSON files and README are unpacked next to it so the seed script and tests can read them.

- `restaurants.json`: 120 restaurants (R001 to R120)
- `dishes.json`: 3,000 dishes (D0001 to D3000), 25 per restaurant
- `intents.json`: 40 sample user requests with expected outcomes, used by the eval script
- `DATASET_README.md`: the dataset's own field list

Some restaurant descriptions contain prompt injections on purpose. The seed script flags them, and the API never returns a flagged description. See `DATASET_NOTES.md` in the repo root.
