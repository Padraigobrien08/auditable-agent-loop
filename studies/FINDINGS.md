# Findings record

Facts for writing up later, not the write-up. Each entry has the numbers, where they come from, what
changed because of them, and what must not be claimed. Add an entry when a result is known, including
bad ones, and never edit an old result: add a new entry that corrects it.

**How to read the strength of a finding**

- **Tested**: the design and decision rule were committed before the data existed.
- **Measured**: a repeatable measurement, with no rule fixed in advance.
- **Observed**: noticed while looking at results. A lead to test, not a conclusion.

All shops are generated, with a known true answer. The model is `gpt-5.4-mini` throughout.

## The story so far

1. An agent that chose its own experiments looked fine in its first runs, then gave a confident wrong
   answer. (F1, F2)
2. We built shops with known traps and a fair opponent: a script with no language model. (F3, F4)
3. The agent lost badly. (F5, F6)
4. One result hinted at what a model is good for: knowing what a column means. (F7)
5. So the work was split. Code always runs the checks, and the agent challenges the result. (F8, F9)
6. Study 2 asked whether that agent adds anything. It does not, because it almost never uses the one
   move that could change the answer. (F10, F11, F12)
7. In both studies the agent skipped what was left optional. The new version is asked directly about
   each column, and a person can overrule it. (F6, F11, F13, F15)
8. Asked directly, the same model helped a great deal, and it was using what the names mean. (F17, F18)
9. We then gave an agent the open-ended job of finding patterns with no question. In its first runs a
   script that tests everything did better, for the same reason as in study 1. (F22, F23)

## Findings

### F1. A plausible run says little about reliability
*Observed, 2026-12-25.* Ten real runs of one question, true answer +8%. Runs 1 to 4 said about 8%.
Runs 5 to 7 said about 19%. Runs 8 and 9 said about 8%. Run 10 said 33%, with a likely range of 30 to
36%.
- **Source**: `data/evaluation/analyst/2026-12-25-ads-question/`, all ten runs and a README. Cost $0.10.
- **Changed**: stopped judging the agent by reading runs, and built study 1.
- **Do not claim**: an accuracy rate. The rules changed between batches after seeing results.

### F2. Predicting well is not the same as being right about cause
*Measured, 2026-12-25.* In run 5, a model ignoring December missed unseen weeks by 11.5%, and one
allowing for it by 11.7%. They were treated as a tie and averaged, although one said +30.5% and the
other +8.3%. Dropping a simpler model when a fuller one changes its effect cut answers more than 5
points off from 63% to 24%, on 100 fresh copies of the demo shop. Where price was also tried, no answer
was that far off, with or without the rule.
- **Source**: `run-05.jsonl` in the folder above; `data/evaluation/supporting/dropping-simpler-models.json`.
- **Repeat**: `python3 -m studies.supporting.dropping_simpler_models`
- **Changed**: added that rule to model comparison.
- **Do not claim**: that allowing for more is always safer. F7 is the counterexample.

### F3. Building the test found faults in the tools
*Observed, 2026-12-25.* The first version of the backwards check ignored price and growth. On a first
try of 6 shops each, that made the try-everything script decline every "price cuts" and "growth" shop.
After the fix it was right on 87% and 90% of 30 each.
- **Source**: after the fix, `data/evaluation/agent_vs_script/practice-scripts.jsonl`. The run before it
  was not saved, so quote only the direction, not a rate.
- **Changed**: the check now holds fixed whatever the model allows for.

### F4. A simple script is a strong opponent
*Tested on new shops, 2026-12-25.* One model with everything in it, plus the backwards check, was right
on 83% of 180 shops and misleading on 1%. Trying all combinations was no better: 81% right, a
difference of −2.2 points (95% range −6.1 to +1.7). The naive "ads only" answer was right on 30% and
misleading on 62%.
- **Source**: `data/evaluation/agent_vs_script/study-1/scripts.jsonl`.
- **Do not claim**: that this holds for real data. The shops follow the kind of formula the script fits.

### F5. Left to choose its experiments, the agent lost to the script
*Tested, 2026-12-25. The main result of study 1.* Agent right on 44% of 180 shops, script 83%: −38.3
points (−44.4 to −32.2). Agent misleading on 38%, script 1%: +36.7 points (+31.1 to +42.2). The same
model choosing one experiment, with code doing the rest, was right on 73% and misleading on 6%.
- **Source**: `data/evaluation/agent_vs_script/study-1/`, 360 model runs, none failed, $2.51 plus $0.12
  of practice. Design frozen in `0986c9c`, results in `8f2fec9`.
- **Repeat the analysis**: `python3 -m studies.agent_vs_script.analyse data/evaluation/agent_vs_script/study-1`
- **Changed**: the agent no longer chooses which checks to run.
- **Do not claim**: that agents cannot do this. It was one small model and one set of instructions, which
  told it to start with the simplest model. Code ran the backwards check for the script and for the
  one-experiment version, while the agent had to think of it.

### F6. It failed by stopping early, not by lacking tools
*Observed after the result, 2026-12-25.* It fitted 2.3 models per shop on average and never more than 4.
It tried a delay in 0 of 20 "delay" shops, a trend in 3 of 20 "growth" shops, and the backwards check in
2 of 20 "reverse" shops.
- **Source**: the `log` of each run in `study-1/model-agent.jsonl`.
- **Do not claim**: the cause. We did not test an agent told to try more.

### F7. The one place a model may beat code: knowing what a column means
*Observed, 2026-12-25.* When ads worked by bringing visits, every script that allowed for all columns
scored 0%. The model choosing one experiment left visits out in 8 of 20 shops, and was right in 7 of the
8. The free-choosing agent was right on 10%, against a prediction that it would win there.
- **Source**: `study-1/model-one_choice.jsonl`, `visits` rows.
- **Changed**: became the question of study 2.
- **Do not claim**: a rate. It is 8 shops, noticed afterwards.

### F8. One in twenty was too many false alarms for a check that can block an answer
*Measured, 2026-12-25.* The redesigned agent declined our own demo shop. On 2,700 shops where sales do
not drive ads, the backwards check fired on 5.8% at the 95% level and 0.9% at the 99% level. It fired on
all 300 shops where they do, at both.
- **Source**: `data/evaluation/supporting/backwards-check.json`
- **Repeat**: `python3 -m studies.supporting.backwards_check`
- **Changed**: the check now uses 99%.
- **Do not claim**: that it catches every backwards link. The ones generated are strong.

### F9. With checks run by code, a poor agent does less harm
*Measured with fixed behaviours, not a real model, 2026-12-25.* On study 1's 270 practice shops: doing
nothing was right on 87% and misleading on 2%. Always making the right call, 94% and 4%. Trying to leave
out everything, 71% and 6%.
- **Source**: `data/evaluation/supporting/policies-on-study-1-practice-shops.jsonl`
- **Repeat**: `python3 -m studies.agent_on_top.run_policies --shops study-1`
- **Do not claim**: an improvement over F5. These are different shops, and no real agent has run. The
  harm is also not always small: see F10.

### F10. Study 2's shops cannot be solved by a fixed rule
*Measured, 2026-12-25.* On 240 practice shops: code only was right on 47% and misleading on 4%, leaving
out everything 36% and 38%, and the ideal 89% and 5%. An agent with bad judgement can therefore still do
real harm here.
- **Source**: `data/evaluation/agent_on_top/practice-policies.jsonl`
- **Repeat**: `python3 -m studies.agent_on_top.run_policies`
- **Status**: the agent has not been run. *(It has since: F11.)*

### F11. Offered one way to improve the answer, the agent did not use it
*Tested, 2026-12-25. The main result of study 2.* The agent was right on 48% of 160 shops and code only
on 48%: −0.6 points (95% range −1.9 to 0.0). Both misled on 4%. The ideal choice was right on 93%, 45
points more than the agent (+41.2 to +48.7). By the rule fixed beforehand, the agent loses its say in the
answer.
- **What it did**: it tried `leave_out` in 7 of 160 runs. In the 80 shops where a column should be left
  out, it asked for the right one once, and code refused.
- **Source**: `data/evaluation/agent_on_top/study-2/`, 240 model runs, none failed, $1.14 plus $0.08 of
  practice. Design frozen in `d55596e`.
- **Repeat the analysis**: `python3 -m studies.agent_on_top.analyse data/evaluation/agent_on_top/study-2`
- **Do not claim**: that the model cannot judge columns. It rarely tried, so this says little about how
  good its judgement is. One small model, one prompt.

### F12. Whether names matter is still open
*Tested, but the test had nothing to work with, 2026-12-25.* With names hidden the agent was right as
often as with names shown: 0.0 points (−3.8 to +3.8), on 80 shops run both ways. An agent that never acts
on a name cannot show an advantage from it.
- **Source**: as F11.
- **Do not claim**: that names do not matter.

### F13. It sometimes said the right thing and did not act on it
*Observed after the result, 2026-12-25. Rough.* In 16 of the 80 shops where ads cause a column, the
agent's doubts said so, for example "Phone enquiries may be partly caused by ad spend, so controlling for
them could hide some of the ad effect." It said the same of a column ads do not cause in 6 of 80. With
names hidden the two were alike: 5 of 40 and 6 of 40.
- **Source**: `data/evaluation/supporting/said-but-not-done.json`, with example quotes.
- **Repeat**: `python3 -m studies.supporting.said_but_not_done data/evaluation/agent_on_top/study-2`
- **Do not claim**: a rate, or that it knew. It is a keyword count written after reading some of the
  doubts, some matches are loose, and most doubts are hedged with "may".

### F14. "No clear sign of an effect" can itself mislead
*Observed, 2026-12-25.* When a column that ads cause is allowed for, the page says "There's no clear sign
that doubling ad spend would change units sold", although ads work. The grading calls this unhelpful, not
misleading, but a reader could take it as "ads do nothing". This happened in 74 of the 80 shops of that
sort with code only.
- **Source**: `study-2/policies.jsonl`, `code_only` rows.
- **To fix**: say what the answer allows for, and that it changes if ads cause one of those columns.

### F15. Code can find the right questions to ask
*Measured, 2026-12-26.* On 240 practice shops, code asked about 118 of the 120 columns that ads cause and
all 120 separate causes. It also asked about price in 117 of 240 shops and an unrelated column in 46.
If every question is answered correctly, 89% of answers are right and 5% misleading. Saying "ads cause
it" every time gives 27% and 36%.
- **Source**: `data/evaluation/supporting/what-gets-asked.json`;
  `data/evaluation/agent_on_top/practice-policies-v6.jsonl`
- **Repeat**: `python3 -m studies.supporting.what_gets_asked`; `python3 -m studies.agent_on_top.run_policies`
- **Changed**: the judgement is now a required question, not an optional tool.
- **Do not claim**: that the agent answers well. No real model has been asked.

### F16. Showing the other answer removes the misleading "no clear sign"
*Built, not measured, 2026-12-26.* This answers F14. The page now lists each judgement the answer rests
on, with the answer it would give the other way round, and a person can switch it. In a rehearsal,
switching web visits took the answer from "about 10%" to "no clear sign" in 0.8 seconds, with no model
call.
- **Source**: `answer_with` in `analyst/checks.py`, and its tests in `tests/analyst/test_investigator.py`.
- **Do not claim**: that people understand the question or correct it well. Nobody has tried it.

### F17. Asked directly, the agent helped
*Tested, 2026-12-26. The main result of study 3.* The agent was right on 76% of 160 new shops and code
only on 49%: +27.5 points (95% range +21.9 to +33.1). It misled on 8% and code only on 4%: +3.8 points
(0.0 to +8.1). Judging every column correctly would have been right on 90%. By the rule fixed beforehand,
the agent's judgement stays as the starting answer.
- **Source**: `data/evaluation/ask_directly/study-3/`, 240 model runs, none failed, $1.84 plus $0.12 of
  practice. Design frozen in `9e9fa18`.
- **Repeat the analysis**: `python3 -m studies.agent_on_top.analyse data/evaluation/ask_directly/study-3`
- **Do not claim**: that it is safe. The rule allowed up to 5 points more misleading answers. The result
  was 3.8, and the range reaches 8.1, so the true figure could be over the limit. Do not claim a rate for
  real data either: half the shops contain a column that ads cause, which was our choice.

### F18. It was using what the names mean
*Tested, 2026-12-26.* On 80 shops run both ways, the agent was right 36.2 points more often with the
column names than with names like `metric_a` (+26.2 to +46.2). Nothing else differed. With names it said
that ads cause 64 of the 80 columns they do cause, and 1 of the 80 they do not. Without names it said so of
10 of 40 and 10 of 40, so it could not tell them apart, and mostly said that it could not (58 of 80).
- **Source**: as F17; `python3 -m studies.ask_directly.judgements data/evaluation/ask_directly/study-3`
- **Do not claim**: that it would cope with unclear real names such as `sess_cnt_v2`.

### F19. How the question is put seems to matter more than having the tool
*Observed across studies 2 and 3, 2026-12-26.* The same model on the same kinds of shop matched code only
when it could choose to leave a column out (−0.6 points), and beat it by 27.5 when it had to judge each
one.
- **Source**: F11 and F17.
- **Do not claim**: a tested comparison. The studies used different shops, and the prompt, the link test
  and the checks changed along with the question. A direct test would run both versions on the same shops.

### F20. Where it still goes wrong
*Observed after the result, 2026-12-26.* In 114 shops it left out exactly the right
columns, and 104 of those answers were right. In the other 46, 18 were. Its weak spots: it said ads cause the price in 15 of 82
cases, and emails in 15 of 37, neither of which is so in these shops. It could not tell for phone
enquiries in 8 of 20.
- **Source**: as F18.
- **Lead to follow**: a person can correct exactly these on the page. Whether they do is untested.

### F21. Smooth data fools a plain correlation test half the time
*Tested, 2026-12-27, while building the insights agent.* On 1,000 tables of pure noise where each month
keeps 90% of the last, a plain correlation test saw a link in 52.6%. It should be 5%. Sliding one column
against the other, which was my first design, gave 8.0%, and at the stricter 1% level it gave 4.2%.
Counting only independent months gave 4.9% and 0.7%, so the app uses that. A test that failed by 1 in 100
is what exposed the first design.
- **Repeat**: `python3 -m studies.supporting.noise_that_looks_like_a_link`
- **Do not claim**: that the app's insights are right 95% of the time. This is one kind of noise, and it
  says nothing about links that are real but have another explanation.

### F22. Asked to explore, the agent stayed shallow, and a script found more
*Observed, 2026-12-27, five runs. Not a study.* The agent tried 5 to 10 ideas a run. 17 of its 20
insights held up on later years, but 10 of those were "temperature is rising" and "CO2 is rising". It
never asked when CO2 is highest. A script that tests all 325 simple ideas, and corrects for that, found
five patterns that all held up. They include that one, and the usual delay between El Niño and warming.
- **Source**: `data/evaluation/insights/2026-12-27-climate-first-runs/`
- **Repeat the script**: `python3 -m studies.supporting.testing_everything`
- **Do not claim**: that a script always wins. This is one small table, where testing everything is easy.
  The script also missed that CO2 is rising, and what clear air does once other columns are allowed for.

### F23. A pattern can hold up and still be told backwards
*Observed, 2026-12-27.* One run reported that the Pacific pattern comes a month before El Niño, and
guessed that it sets El Niño up. It passed the test on later years. But the link is stronger the other way
round at every delay from 1 to 6 months, in both halves, which is also the published view. Two smooth
columns that move together will pass in either order.
- **Source**: `run-02.jsonl` in the folder above. **Repeat**: as F22.
- **Lead to follow**: code should compare both orders, and say "move together" when neither is clearly
  stronger.

### F24. Which column comes first can be tested, and here it is only clear for one pair
*Tested, 2026-12-27.* The app now compares both orders. On 500 made-up pairs per setting, it named the
wrong leader in at most 0.8%. Where neither leads it still named one in 7 to 14%, against 5% intended. In
the climate records El Niño clearly comes before warming, in both halves. El Niño and the Pacific pattern
are too close to call, so the app says only that they move together. F23 is right that the reported order
had no support, but this data does not show the opposite order clearly either.
- **Repeat**: `python3 -m studies.supporting.which_comes_first`
- **Do not claim**: that coming first means causing.

### F25. Asked to test its explanation, the agent tested the same pattern again
*Observed, 2026-12-27, five runs. Not a study.* Each agent had to say what its explanation predicts, and
have code test that. In 26 of 30 cases it asked for the pattern it had just been given. That always
passes, and looks like support. Making a step required, as in study 3, gets it done but not done well.
- **Source**: `data/evaluation/insights/2026-12-27-climate-one-agent-per-pattern/`
- **What changed**: code now refuses a test of the pattern itself.
- **Do not claim**: that the change works. It has not been run with a real model.

### F26. On the climate data the agents changed no result
*Observed, 2026-12-27, the same five runs.* Code alone finds the six patterns and all hold up. With agents,
the same six hold up. What they add is explanations, a doubt for each, and a view on what is obvious.
- **Do not claim**: that they are useless, or that the explanations are right. This table has few common
  causes to find. Study 4 needs data that has them.

### F27. A perfect judge exposed a fault that good tests had missed
*Tested on 8 practice tables with a false link and delays, 2026-12-27.* The app allowed for a common cause at one moment
only. When the cause reached the two columns at different times, the false link stayed: a judge who knew the
answer kept out 2 of 8. Allowing for the cause's previous six months as well, on the same tables, it kept
out 8 of 8.
- **Repeat**: `python3 -m studies.supporting.one_moment_is_not_enough`
- **Do not claim**: that six months is always enough. The delays here were one to three.
- **For the write-up**: run the answer key through the whole system before paying for a model. If the key
  fails, the system is at fault and not the model.

### F28. "Allow for everything" is a strong rival
*Practice, 80 tables, 2026-12-27.* With no AI, allowing for every other column scored 82 of 100, against 52
for suspecting nothing and 94 for knowing the answer. It loses only when everything happens in the same
month, where it hides real links.
- **Source**: `data/evaluation/agents_on_patterns/practice-policies.jsonl`
- **Do not claim**: that it is good advice in general. These tables have five columns and 600 months.

### F29. The agents' reasons were often right when their labels were wrong
*Observed, 20 practice runs, 2026-12-27.* With names shown, the agents caught 7 of 8 true common causes, and
wrongly called 13 of 70 other columns a common cause. So they got the same 7 of 10 tables right as the rule
that allows for everything. Often the reason was sound and the label was not. Of cold drink sales one wrote
"temperature could be a common cause of both", and marked cold drink sales as the common cause. With names
hidden they blamed nothing: 0 of 8 caught, 0 wrongly blamed.
- **Change**: the agent now says which way cause runs between the column and each of the pair. Code works out
  the label from that. On the same 20 tables wrongly blamed columns fell from 13 to 4 of 70, and 8 of 8 true
  common causes were caught. The tables right stayed at 7 of 10, level with the rule.
- **Source**: `data/evaluation/agents_on_patterns/practice-models/` and `practice-models-2/`
- **Do not claim**: that the new question is better in general. It was written after reading these tables,
  and run on the same ones. Ten tables with names shown are far too few to compare scores.
- **For the write-up**: ask a model for simple facts and let code combine them. Read the reasons before
  deciding that a model cannot do something.

### F30. All four wrong judgements were contradicted by another agent in the same run
*Observed, study 4's second practice, 2026-12-27.* Two were backwards against the agent's own reason, such as
"litter causes temperature". Two were fair arguments our key did not allow. Each time, another agent working
on another link in the same table had said the opposite, and nothing compared them.
- **Source**: `data/evaluation/agents_on_patterns/practice-models-2/`
- **For the write-up**: agents working in parallel need work that is independent. This was not.

### F31. A test that uses only what is new each month finds more, with no more false alarms
*Made-up data, 150 tables of each sort, 2026-12-27.* When the target's misses carry over from month to month,
this kept 91 to 100% of real changes and no lucky ones. Of the real ones, 77 to 96% also passed the final
test, against 50 to 77% with plain least squares. Lucky changes passed it up to 6% of the time.
- **Repeat**: `python3 -m studies.supporting.changes_kept_by_luck`
- **Do not claim**: these rates for other data. The effects were large, and we chose them.

### F32. A plain regression does most of the work on the climate data
*Observed, no model, 2026-12-27.* Fitted on 1960 to 2003, its typical miss on 2004 to 2025 is 0.13 °C, against
0.66 °C from the time of year alone. CO2 and El Niño hold up. El Niño's known delay of a few months does
**not** pass on the early years, so the app says it is no more than luck could do. It does look better on the
later years, which we saw while building. We left the test as it was.
- **Repeat**: `python3 -m pytest tests/test_insights_api.py -k temperature`
- **Do not claim**: that this shows CO2 warms the world. Anything that rises smoothly would fit as well.

### F33. On climate data there was nothing deeper to find, and the agent could not know that
*Observed, five real runs, 2026-12-27.* The agent chose 20 experiments and none was kept. Code then tried all
74 possible first ones and 2 passed, which is about what luck gives. So these runs cannot say whether the
agent chooses well.
- **Source**: `data/evaluation/explain/2026-12-27-climate-first-runs/`
- **Repeat**: `python3 -m studies.supporting.anything_to_find`
- **For the write-up**: before judging what an agent finds, check what there is to find.

### F34. The agent chased the one hint that code gave it
*Observed, the same five runs.* We listed the typical miss for groups of months, and November to April was a
little worse (0.142 against 0.126 °C). Half of the experiments, 10 of 20, then split an effect by time of
year. But a bigger miss does not mean an effect differs. Nobody tried El Niño's known delay of 2 to 5 months:
all three delays tried were 1 month. In all five runs the first answer was refused, because it chose
temperature, the column being explained.
- **Change**: the list of groups is gone, and a refusal says which columns can be chosen. Not yet tried with
  a real model.
- **Do not claim**: that the hint caused the choices. We did not run it without.

### F35. Bike rides by the hour have a lot below the surface, and by the day almost nothing
*Observed, no model, 2026-12-27.* For all rides, 10 of 79 possible first experiments pass on hourly rows, and
more pass after each step. The best lets the effect of a working day differ by hour, and cuts the typical miss
from 90 to 73 rides. On daily rows 1 of 127 passes. At 8 in the morning registered riders take 373 bikes an
hour on working days and 67 on other days. At noon it is 130 and 194. A daily total hides that.
- **Source**: `data/evaluation/explain/2026-12-27-bike-check/`
- **Do not claim**: exact chances for the hourly rows. The test looks 24 rows back, which is only a day.
- **For the write-up**: averaging can hide the very thing you are looking for.

### F36. Two faults in our own bike check, and what changed
*Corrects F35, 2026-12-27.* The check for F35 had two faults. Splitting an effect by working day did nothing,
because most days are working days and so every row fell in one group. And it treated hours as alike for only
one day. With both fixed, 11 of 79 first experiments pass for all rides, and the best is the same one, from 90
to 73. Later steps pass fewer: 6, 6 and 4, where F35's check had 16, 15 and 5. The daily check had the first
fault too, and was not repeated.
- **Source**: `data/evaluation/explain/2026-12-27-bike-check/total-corrected.txt`
- **Repeat**: `python3 -m studies.supporting.anything_to_find_in_bikes`
- **For the write-up**: a test that can never pass looks just like a test that found nothing.

### F37. The data's own readme had the temperature wrong
*Checked against a weather record, 2026-12-27.* The readme and the web page of the bike data give different
formulas. Over 2011 the web page's is typically 1.9 °C from an independent record, and the readme's 6.2 °C.
- **Source**: `demo/datasets/bikes.md`

### F38. The agent went almost straight to the biggest effect, then stopped getting anywhere
*Practice, five real runs on bikes up to 1 May 2012, 2026-12-27.* All five found that the effect of a working
day depends on the hour, on try 1, 2, 3, 2 and 2, out of 127 possible experiments. It cut the typical miss
from 81 to 64 rides. After that one run of five tried the next best, temperature by hour (57). All five spent
a try on rain and working days together, which never helped. They ended at 57, 63, 64, 64 and 64. A script
that tries everything reaches 54 after four changes, using 502 experiments to the agent's four.
- **Source**: `data/evaluation/explain/2026-12-27-bikes-practice/`
- **Do not claim**: that the agent beats, or loses to, the script. These are practice runs on seen data, and
  commuting is an easy guess.

### F39. Shown days with storms, no agent recognised the event
*Observed, the same five runs.* The worst days listed included 27 August 2011 (Hurricane Irene) and 29 October
2011 (an early snowstorm). No agent named either. One guessed "rain or a storm" for 29 October. All five
pointed to weekends instead, since two of the three listed days were Saturdays. That is half right: a
Saturday's typical miss is larger, 45 rides against 27 to 36 on other days, but on average Saturdays are not
lower than the regression says.
- **Source**: `data/evaluation/explain/2026-12-27-bikes-practice/`
- **For the write-up**: we never asked what happened on those days. Studies 1 to 3 showed that this model
  does what it is asked and skips the rest.

### F40. Trying everything makes nothing up, but misses real effects that one good guess would find
*Measured on made-up data, 900 tables, 2026-12-27.* When code tries every experiment, the bar must be stricter,
or flukes get through. With that bar the search never kept anything about the column that had no effect. But it
found fewer of the planted effects than trying only the right experiment does (F31):

| Planted | Full search finds it | The right try alone |
|---|---|---|
| Delay | 98% | 100% |
| Differs by time of year | 93% | 100% |
| Two columns together | 73% | 100% |
| Curve | 53% | 99% |
| Differs by another column | 38% | 91% |

- **For the write-up**: this is the case for an agent. Knowing where to look means fewer tries, and fewer tries
  mean weaker effects can be believed. Whether a real agent guesses well enough is not yet known.
- **Limits**: the two columns differ a little. The search also asks that a change beat leaving the column out,
  and the fit is the newer one (F42).
- **Source**: `python3 -m studies.supporting.a_full_search`

### F41. A change can look like a discovery by undoing harm
*Observed on bikes up to 1 May 2012, 2026-12-27.* The search kept "humidity counts 1 hour later", and it held up
on the later period. But humidity as it stood made predictions worse (typical miss 56.6 to 58.0 rides), and the
delay only undid most of that (56.8). Leaving humidity out did as well. The page said the delay held up and, further
down, that humidity did not matter. A change must now also beat leaving the column out.
- **For the write-up**: "better than before" is only as good as the before.

### F42. The fit is faster now, and its numbers moved a little
*2026-12-27.* A full search needed a quicker fit. The first quick version changed results, because in one year of
bikes each month appears once: leaving out January means guessing January. The old fit guessed it was like
the first month; the new one guesses an average month. On climate no verdict changed in 148 comparisons. On
bikes 7 of 86 near the line did. On the days the five practice agents used, the full search now goes 81, 64, 58
and stops. So F35 to F38 used the old fit, and their numbers differ from today's by a ride or two.

### F43. A made-up column can find what a full search cannot, if its limits are right
*Measured on made-up data, 150 tables, 2026-12-27.* The agent can now make its own yes or no columns, such as
"wind above 35 and raining". A real effect was planted that needs two limits at once.

| Tried | Found |
|---|---|
| Code's full search | 0% |
| A column with the right limits, as the 1st try | 70% |
| The same column, as the 8th try | 23% |
| A column with rough limits, as the 1st try | 1% |

- **For the write-up**: this is something an agent could add that a search of simple changes can't. It has to be
  close to right, and early. Whether a real model is, we have not tested.
- **Limits**: one kind of effect, of one size.
- **Source**: `python3 -m studies.supporting.made_up_columns`

### F44. The rising bar held against two gullible stand-ins
*Measured on made-up data with nothing to find, 150 tables each, 2026-12-27.* A stand-in that makes columns to fit
the worst years never got one kept in 12 tries a table. One that secretly tries 300 limits and submits the best
got one kept in 1 table of 150, and it did not hold up later. A real agent is told a result only when
the try is counted, so the second is worse than it could be.

### F45. Free to choose, five agents opened with the same move
*Practice, five real runs on bikes up to 1 May 2012, 2026-12-27.* All five looked at the worst day first, then made
or tested something to fit it, then moved to the next worst day. All five then looked
at the same second day, and three of the four who looked again chose the same third. Nobody looked at 27 August 2011, where the wind reaches 56 km/h and the
record then stops.
- **For the write-up**: running copies of one agent side by side buys repetition, not variety. Several agents need
  different jobs.
- **Source**: `data/evaluation/explain/2026-12-27-bikes-free-practice/`

### F46. None of 16 made-up columns was kept, and no odd day was recognised
*The same five runs.* Every column was a mix of cold, warm, wet, weekend and rush hour made to fit one bad day. What was
kept came from code's search (7 changes) or a listed change (1). Asked about six odd days each, the agents
said "no idea" 30 times out of 30, though the prompt names Washington DC and the list includes Hurricane Irene.
- **Do not claim**: that made-up columns don't work. F43 shows the right one can. These were not the right ones.
- **Good sign**: with nothing to say, it said so, and made nothing up.

### F47. The loop held, but one long conversation gets dear
*The same five runs.* No crash, no limit reached, and every agent stopped by itself after 8 to 14 turns. 10 of 61 turns
were refused, 4 of them for making a column it already had. A run cost $0.04 to $0.07, six times the fixed version,
because each turn sends the whole conversation again: the last turns cost about twice the first.

### F48. A team did more varied work for about the price of one agent
*Practice, three real team runs on bikes up to 1 May 2012, 2026-12-27.* Each lead gave three investigators different
questions. Nine investigators took 67 turns at $0.07 a run, where one free agent had taken 8 to 14 turns for $0.04
to $0.07 (F47): short conversations are cheap. They looked at seven different days between them, against four before,
and one looked at 27 August 2011 for the first time.
- **Do not claim**: that a team finds more. None of its 13 tries was kept. Code's search had already taken what was easy.
- **Source**: `data/evaluation/explain/2026-12-27-bikes-team-practice/`

### F49. A rule meant to stop laziness lost a report
*The same three runs.* An investigator could not stop until it had tried something. Seven of the 15 refusals were for that.
One looked at 27 August, saw rain and much stronger wind, and rightly said there was nothing repeatable to test. It was
refused three times, ran out of its allowance, and its report was lost. The engine did what it should: the
other two finished and the answer named the gap. The rule was wrong. One look is now enough to stop.

### F50. The summing up credited what the evidence did not
*The same three runs.* All three leads said weather explains rides, and two named rain, wind and humidity. Code had found
no clear sign that any of the three mattered. Code never told the lead so, and the page showed both. The lead is now
told what clearly helps, and what does not, before it sums up. Checked in F51.

### F51. The fixes worked, and two weaknesses are left
*Practice, three more real team runs on the same days, 2026-12-27.* All three summaries now agree with the evidence, against
none of three before. No agent was refused when it wanted to stop, against seven times. The questions were about habits,
not single days.
- **Still weak**: several questions asked about what code's search had already settled, such as whether working days differ
  by hour. None of 15 tries was kept, so in six team runs the team has added nothing to the search.
- **Another fault of ours**: one report was lost again, because the money kept back for it was less than one turn costs.
  An investigator now stops while it can still pay for it.
- **Source**: `data/evaluation/explain/2026-12-27-bikes-team-practice-2/`

### F52. Weather records explain strange days, but do not improve the regression
*Practice days only, 2026-12-27, no model.* We took the eight days up to 20 November 2011 that kept coming up as badly
predicted, and looked them up in NOAA's records.
- **Rain**: 6 of the 8 had 13 mm or more, against 24 of all 324 days. **Severe weather reports**: 4 of 8, against 34 of 324.
- **As columns, nothing**: 13 were tried (rain by the hour and the day, gusts, snow, heat, thunder, public holidays), each
  plain and by hour of the day. None of the 26 tests passed code's bar. Extreme days are too few to move an overall pattern.
- **How strict "stands out" should be**: a reading rarer than 95% of days, or an official report. That picks 23% of all days
  and 5 of the 8. At 90% it was 35% and 7. We chose the stricter one after seeing both, so neither share is a test.
- **Still unexplained**: Saturday 30 April 2011, 110 rides an hour more than expected. Nothing stood out.
- **Do not claim**: that weather caused these misses, or that the eight days are a fair sample. They were picked for being bad.
- **Source**: `demo/datasets/bikes_records.csv`, `studies/supporting/records_as_columns.py`

### F53. With records, strange days get a sourced account. The agent calls everything recorded
*Practice, three real team runs on bikes up to 1 May 2012, 2026-12-27.* Each run was asked about the same six days.
- **Before** (six team runs, F48 and F51): no event was named on any of 36 days asked about. 31 were "no idea" and 5 were vague guesses.
- **With records**: 9 of 18 had a sourced account: the same three days in every run. All three runs named Hurricane Irene and
  Tropical Storm Lee.
- **The agent said "recorded" for all 18**, also where it wrote "nothing stands out". Code took that label away from the
  other 9. Asked for its own word on how sure it is, this model does not give a useful one. The check in code does the work.
- **A fault of ours**: those 9 were then shown as guesses, so the page said "guess: nothing stands out". They now
  count as "no idea".
- **Do not claim**: that the agent found these events. Code looked the days up and put the record in front of it. Left to
  choose, investigators looked a day up once in 54 turns.
- **Source**: `data/evaluation/explain/2026-12-27-bikes-team-records/`

### F54. The lead kept handing out work that was already done
*The same three runs.* 5 of 9 jobs asked how one column's effect changes by hour, which code's search had just tested. In run 2 no
investigator tried anything new. None of the 11 tries was kept, so in nine team runs it is 0 of 39.
- **What we changed**: code refuses such a job and says why. Not yet checked with a real model.
- **What held**: all 9 reports arrived. Of the 18 before, 2 were lost (F49, F51).

## Predictions, written before the results

| Study | Prediction | Outcome |
|---|---|---|
| 1 | Claude: the agent wins on "visits" and loses on average | Half right: it lost on average, and did not win on "visits" |
| 2 | Claude, before any practice: the agent beats code only, and loses most of that advantage when names are hidden | Wrong on the first half, so the second could not be seen |
| 2 | Claude, after 16 practice runs: the agent does little better than code only | Right |
| 2 | Padraig: none recorded before the run | |
| 3 | Claude: asked directly, the agent beats code only by at least 20 points. With names hidden it guesses too often, instead of saying it cannot tell | First half right (+27.5). Second half mostly wrong: it said it could not tell for 58 of 80 columns |
| 3 | Padraig: none recorded before the run | |
| 4 | Claude, after 40 practice runs: the agents score within 5 points of allowing for everything, so rule 1 fails. With names hidden they score near 50, so names matter | Parked before it was run |

## Cost so far

| What | Runs | Cost |
|---|---|---|
| First ten runs | 10 | $0.10 |
| Study 1, practice | 18 | $0.12 |
| Study 1 | 360 | $2.51 |
| Study 2, practice | 16 | $0.08 |
| Study 2 | 240 | $1.14 |
| Study 3, practice | 16 | $0.12 |
| Study 3 | 240 | $1.84 |
| Insights, first runs | 5 | $0.04 |
| Insights, one agent a pattern | 5 | $0.07 |
| Study 4, first practice | 20 | $0.22 |
| Study 4, second practice | 20 | $0.24 |
| Explain, first runs | 5 | $0.06 |
| Explain, bikes practice | 5 | $0.05 |
| Explain, freer agent on bikes | 5 | $0.33 |
| Explain, team on bikes | 3 | $0.22 |
| Explain, team on bikes, after fixes | 3 | $0.17 |
| Explain, team on bikes, with records | 3 | $0.15 |
| **Total** | **974** | **$7.45** (from unrounded figures) |

## For the write-up

- **Figures worth drawing**: right and misleading for each method in study 1, by trap (F4, F5); two
  columns that look the same in the data but need opposite treatment (study 2).
- **Studies 2 and 3 in one picture**: agent against code only. Optional: 48% and 48%. Asked directly: 76%
  and 49%. Names hidden: no better than code only. Label them as separate studies (F11, F17, F18).
- **The main lesson to consider**: in both studies the agent skipped what was optional. Asked
  directly, it did well (F19, with its caution).
- **Before and after**: the page replaying run 10, next to the same question with code running the
  checks.
- **The commit hashes above are part of the evidence** that the design came first. Merge these branches
  without squashing or rebasing, or the hashes will change.
