# Reproducibility

For every reported result, record:

- the ValueScope release commit;
- the scanned repository, base commit, and target commit;
- the model configuration fingerprint and endpoint access date;
- the prompt and taxonomy fingerprints;
- the result JSON and credential-free audit JSON;
- whether the profile cache was hit;
- whether supplemental GitHub history was enabled and available.

Do not claim that a model version is immutable unless the provider documents an
immutable identifier. If a named model is moving, repeat the run and report the
date. Do not compare a cached profile created with a different fingerprint.

The public artifact should include configuration, schemas, tests, and aggregate
results. It should exclude API tokens, `.env`, private datasets, raw downloaded
repositories, and any model transcript that contains non-public source code.

