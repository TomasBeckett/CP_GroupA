# FCIP AML Sampling Report

## 1. Source dataset
- File: `FCIP_Transaction_350000_FK_FIXED(4).csv`
- Original rows: 350,000
- Original columns: 27
- Original scenario distribution:
| scenario_label   |   count |
|:-----------------|--------:|
| NORMAL           |  298500 |
| SUSPICIOUS       |   35000 |
| EDGE_CASE        |   16500 |

## 2. Sampling method
- Sampling target: 2,500 rows per group
- Random seed: 42
- AML groups: sampled only where `synthetic_pattern` matches the typology AND `scenario_label == SUSPICIOUS`
- NORMAL group: sampled only where `scenario_label == NORMAL`
- Sampling was without replacement.
- Original columns were retained; `aml_type` and `aml_label` were added.
- Original source file was not modified.

## 3. Sampling summary
| aml_type                    | synthetic_pattern        | source_scenario_label   |   available_before_sampling |   sampled_rows |   unique_transaction_ids | validation_status   |
|:----------------------------|:-------------------------|:------------------------|----------------------------:|---------------:|-------------------------:|:--------------------|
| AML-01 Structuring          | P02_STRUCTURING          | SUSPICIOUS              |                        6000 |           2500 |                     2500 | PASS                |
| AML-02 Rapid Fund Movement  | P03_RAPID_FUND_MOVEMENT  | SUSPICIOUS              |                        4500 |           2500 |                     2500 | PASS                |
| AML-03 Sudden Spike         | P04_SUDDEN_SPIKE         | SUSPICIOUS              |                        4000 |           2500 |                     2500 | PASS                |
| AML-04 Dormant Reactivation | P05_DORMANT_REACTIVATION | SUSPICIOUS              |                        3500 |           2500 |                     2500 | PASS                |
| AML-05 High Velocity        | P06_HIGH_VELOCITY        | SUSPICIOUS              |                        5000 |           2500 |                     2500 | PASS                |
| AML-06 Circular Pattern     | P11_CIRCULAR_PATTERN     | SUSPICIOUS              |                        3000 |           2500 |                     2500 | PASS                |
| AML-07 Many-to-One          | P09_MANY_TO_ONE          | SUSPICIOUS              |                        3000 |           2500 |                     2500 | PASS                |
| AML-08 Unusual Settlement   | P10_UNUSUAL_SETTLEMENT   | SUSPICIOUS              |                        2500 |           2500 |                     2500 | PASS                |
| NORMAL                      | NORMAL                   | NORMAL                  |                      298500 |           2500 |                     2500 | PASS                |

## 4. Final validation
- Final row count: 22,500
- Final column count: 29
- Unique transaction IDs: 22,500
- Duplicate transaction IDs: 0
- Total missing values in sampled dataset: 0
- AML label consistency: PASS
- AML pattern consistency: PASS

## 5. Final class distribution
| aml_label   |   count |
|:------------|--------:|
| SUSPICIOUS  |   20000 |
| NORMAL      |    2500 |

## 6. Notes for Isolation Forest
`aml_type` and `aml_label` are reference/evaluation columns and must NOT be included as model input features.
Do not use `synthetic_pattern` as an input feature because it directly identifies the generated pattern group.
Isolation Forest is an unsupervised anomaly-detection algorithm. This balanced sample is suitable for controlled group-wise experiments, but it does not represent real-world AML prevalence. Retain the original dataset or an untouched original-distribution test set for additional evaluation.

## 7. Result
Sampling and validation completed successfully.
