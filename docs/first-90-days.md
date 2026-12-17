# First 90 days on a homepage platform team

A plan written from the outside, so every step starts with checking my assumptions against how things actually work.

## Days 1 to 30: learn the system and ship something small

- **Map every task type that exists today.** Who owns it, where its data comes from, what its actions call, how it is ranked, and how often it's completed versus dismissed. This becomes the first draft of the ontology, built from the real system rather than my guesses.
- **Measure before changing anything.** Latency of the feed by percentile and by task type, completion rate per task type, and how long tasks sit before someone acts.
- **Ship one fix that helps another team.** Pick the most common request product teams make to the homepage team and make it self-serve.

## Days 31 to 60: one contract

- **Write the shared task contract** with two or three willing teams. Start with standard actions and the detail view, the parts every team re-implements.
- **Add the validator to CI** so a bad task definition fails in review, not in production.
- **Move one existing task type onto the contract** end to end, and compare its latency and completion rate before and after.

## Days 61 to 90: ranking that improves itself

- **Normalise every task into shared signals** (category, urgency, dollars, volume) using field roles, so one model can rank them all.
- **Run the learned ranker as an experiment** against the current rules, with exposure logging and a holdout, measured on task completion and time to completion.
- **Open the authoring agent to product engineers** behind review: plain English to a draft spec, validated, with ontology extensions going through an owner's approval.

## How I'd know it worked

A new task type ships as a reviewed spec in under a day, with no feed-service change. Completion rate goes up for the experiment group. Feed latency stays inside its budget as task types grow.
