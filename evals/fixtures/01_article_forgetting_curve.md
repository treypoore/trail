---
kind: text_note
title: "Why We Forget (and How Spacing Fixes It)"
author: "Trail eval fixture (original text written for testing)"
---

# Why We Forget (and How Spacing Fixes It)

In the 1880s the German psychologist Hermann Ebbinghaus ran one of the first careful experiments on memory, and he ran it on himself. He memorized lists of nonsense syllables such as "DAX" and "BOK", chosen so that no prior meaning could help him, and then tested how much he still remembered after different delays. He published the results in 1885.

To measure memory precisely, Ebbinghaus used what he called the savings method. He timed how long it took to learn a list the first time, then timed how long it took to relearn the same list later. If relearning took less time, the difference was the "savings," which showed that some memory remained even when he could not consciously recall the list.

## The forgetting curve

Plotting his savings over time produced what we now call the forgetting curve. The curve drops steeply at first and then flattens. Most of the loss happens in the first hours and days after learning, and whatever survives that early drop fades much more slowly afterward. The exact numbers depend on the material and the learner, but the shape (a fast early decline followed by a long, shallow tail) has been reproduced many times since.

The practical lesson is uncomfortable: if you read an article once and never return to it, most of what you could have retained is gone within a few days. Re-reading the same article many times in one sitting does not change this much, because the curve starts again from the end of that sitting.

## The spacing effect

Ebbinghaus also noticed that how you schedule practice matters. Distributing study sessions across time produced better retention than cramming the same amount of practice into one session. This is known as the spacing effect: for the same total study time, spaced practice beats massed practice.

One way to think about why spacing works is that each review interrupts the forgetting curve at a point where the memory has weakened but is not yet gone. Successfully retrieving a partly-faded memory appears to strengthen it more than reviewing something you still remember perfectly. After each successful review, the memory decays more slowly than before, so the next review can wait longer.

## Spaced repetition systems

Spaced repetition turns the spacing effect into a schedule. Instead of reviewing everything every day, a spaced repetition system shows each item just before you are likely to forget it, then increases the interval after each successful recall. A card you know well might come back after a week, then a month, then several months. A card you forget comes back soon.

Early systems used fixed rules. The Leitner system, for example, moves paper flashcards between boxes: a correct answer promotes a card to a box that is reviewed less often, and a mistake sends it back to the first box. Software later replaced boxes with formulas. SM-2, the algorithm behind early versions of the SuperMemo software, gives each card an "ease factor" that multiplies the interval after each review.

Newer schedulers such as FSRS (the Free Spaced Repetition Scheduler) model each card's memory with two quantities, stability and difficulty, and estimate the probability that you can still recall the card right now. That probability is called retrievability. The scheduler picks the next review date so that retrievability will have fallen to a target level, such as 90 percent, when the card comes due. Raising the target retention means more frequent reviews; lowering it means fewer reviews but more forgetting.

## Desirable difficulty

Spacing is one example of a broader idea: some conditions that make learning feel harder in the moment produce better long-term retention. Researchers call these desirable difficulties. Spacing feels harder than cramming because you have partly forgotten the material by the time you review it, and that extra effort is exactly what makes the memory more durable. Cramming feels productive because everything is fresh, which is why learners often prefer it even though it produces worse retention a week later.

## What this means for self-learners

If you learn from podcasts, videos, and articles, the forgetting curve is working against you every day. Three habits help:

1. Capture the key ideas soon after you consume something, while they are still fresh.
2. Turn those ideas into questions you can answer from memory, not just notes you can re-read.
3. Review those questions on a spaced schedule, letting the intervals grow as the ideas become stable.

None of this requires more total study time. It requires putting the same time in the right places.
