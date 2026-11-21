# Total cost is computed in plain code, with stacking rules stored as data

The language model never does price arithmetic. A tested function computes total cost from offers, shipping and the shopper's account benefits, applying each benefit's stacking rule stored as data. We chose this over letting the model reason about prices because models make arithmetic and rule-combination mistakes, and a wrong saving is worse than no answer. When a stacking rule is unknown, the result shows the safe best case and says stacking is unconfirmed.
