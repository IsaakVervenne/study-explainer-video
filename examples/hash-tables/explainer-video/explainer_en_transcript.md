# How full can a hash table get?

Example of the study-explainer-video skill, made from its own two-page test document · 3 min

## 1. How full can a hash table get?

Your program looks something up in a table. It takes two steps. A week later there is more data, and the same lookup takes fifty. Nothing in the code has changed.

The document we are looking at measured where that comes from. The answer fits in one table and one curve.

## 2. Background · A full slot sends you to the next one

A hash table turns a key into a slot number. If that slot is taken, linear probing simply tries the next one, and the next, until it finds a free slot.

Looking a key up follows the same path. It stops at the key itself, or at the first free slot. That free slot proves that the key is not there.

So the length of those occupied runs decides how fast you are. And the fuller the table, the longer the runs.

## 3. Method · Count slots, not seconds

The method is simple. Fill a table of about ten thousand slots with random keys, up to a chosen load. Then count how many slots a lookup inspects. Do that for forty tables per load, and take the average.

They compare that with two classic formulas by Knuth. Alpha is the load. Look at the square in the second one: that is for keys that are absent.

## 4. Pause · Before you see the numbers

> **Question:** Why is looking up an absent key more expensive than a present one?
>
> **Answer:** A present key is found somewhere **along** the run. An absent key is only ruled out at the **end** of it, at the first free slot (p. 2).

Quick check. Why would a key that is absent cost more than a key that is present? Think it over, and press space when you're ready.

A key that is present is found somewhere along the run. An absent key is only ruled out at the very end, at the first free slot.

## 5. Result · Failed lookups get expensive first

*[Visual: Table 1, p. 1: average number of slots inspected per lookup]*

Here is Table 1. The load goes up from top to bottom. On the left, keys that are present. On the right, keys that are absent.

At seventy percent, a failed lookup inspects about six slots. That is still fine.

At ninety percent it is forty-nine. Eight times as many, for a table that is only a little fuller.

And notice that the measurements follow the formulas closely, until the last row. The formulas are meant for very large tables, and this one is not that large.

## 6. Result · The curve bends long before 100%

*[Visual: Figure 1, p. 2: slots inspected against load]*

Figure 1 shows the same numbers as a curve. The blue line, for keys that are present, stays low for a long time.

The red line, for absent keys, leaves the ground around seventy percent.

So the rule of thumb is: make the table bigger at about seventy percent. Waiting until ninety saves a fifth of the memory, and makes failed lookups eight times as expensive.

## 7. Read it yourself · Two things the numbers do not say

Two warnings from the document itself. The keys were random. Real keys with a weak hash function clump more.

And they counted slots, not time. Neighbouring slots often share a cache line, so in practice linear probing is faster than these counts suggest.

The whole document is two pages. If you only read one thing, take Table 1, and work out the row for eighty-five percent yourself. See you in the next video!
