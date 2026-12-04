# Orange visual exercise

1. Run the evidence notebook or local evidence command. Obtain `orange_train.csv` and `orange_validation.csv`. The train input contains approvals in the training period with delivery outcomes already visible at the training cutoff. Validation contains separately dated orders and labels available by the validation maturity cutoff.
2. In Orange Data Mining, add two **File** widgets and name them **Chronological train** and **Chronological validation**. Open each file. Set `late` to **Categorical** with the **Target** role in both. Set `customer_state` to categorical if Orange did not infer it. The remaining columns are numeric features.
3. Add **Logistic Regression**, **Random Forest**, and **Test & Score**. Connect **Chronological train → Test & Score → Data** and **Chronological validation → Test & Score → Test Data**. Connect both learner outputs to the **Learner** input.
4. In **Test & Score**, choose **Test on test data**. Set Random Forest to 120 trees, maximum depth 8 and a replicable seed option. Record the validation AUC and confusion matrix. Optionally connect **ROC Analysis** and set late class `1` as positive.
5. Use the Python evidence figures for the fixed-budget replay and the jury claims. Orange's visual exercise uses its own preprocessing and learner defaults. Its evaluation uses the validation file and does not access the final chronological test period.

See the [Orange Test & Score widget reference](https://orangedatamining.com/widget-catalog/evaluate/testandscore/).
