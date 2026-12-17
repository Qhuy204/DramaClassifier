# Model artifact

`drama_classifier.npz` is the current NumPy logistic-regression baseline. It combines hashed caption unigrams/bigrams with IDF and thumbnail grayscale/color features. The model was trained from 1,566 caption-reviewed labels (1,111 drama, 455 non-drama). Caption-rule and model-generated pseudo-labels remain excluded until reviewed.

There is no held-out evaluation yet; treat scores as ranking signals pending evaluation.
