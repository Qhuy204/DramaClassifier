# Model artifact

`drama_classifier.npz` is the current NumPy logistic-regression baseline. It combines hashed caption unigrams/bigrams with IDF and thumbnail grayscale/color features. The model was trained from the 1,194 curated labels only. Caption-rule and model-generated pseudo-labels remain excluded until reviewed.

There is no held-out evaluation yet; treat scores as ranking signals pending evaluation.
