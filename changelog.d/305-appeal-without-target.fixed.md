An appeal no longer needs a target. Leave **Target amount** empty (or enter 0) for one that's always
open, such as running costs, and it shows "Rs 3,000 raised" with no progress bar, or nothing until
something is raised, instead of "Rs 3,000 raised of Rs 0". Each language's copy of an appeal has its
own target, so change it on each. The dashboard's Fundraising overview adds these appeals up in a
sentence of their own. In the API, `target_amount` and `progress_percent` are null for an appeal
without a target ([#305](https://github.com/dipbazz/trayi/issues/305)).
