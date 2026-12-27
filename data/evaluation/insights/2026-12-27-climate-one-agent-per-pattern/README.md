# Five real runs with one agent for each pattern

`demo/datasets/climate.csv`, model `gpt-5.4-mini`, prompt version 2, 2026-12-27, $0.07 in total. Every run
made is here, one event per line. This was to see what the agents do, not a study.

Code found the same six patterns every time, as it must. All 30 insights held up, and each one got an
explanation. What the agents did with them:

- **26 of 30 tests of their own explanation were the same pattern again**, and one agent had none to
  offer. Only 3 tested something else: two that CO2 is rising, one that temperature has a yearly high.
- **They removed nothing.** Every pattern was still there after allowing for what they blamed.
- **4 of 5 blamed global temperature for the link between El Niño and the Pacific pattern.** Temperature
  follows El Niño, so it is a result, not a cause. They were not offered that answer. It did no harm here:
  a typical swing went from 0.41 to 0.39 points.
- **The explanations name real mechanisms**, such as northern plants for the CO2 peak. Nobody has scored
  them.
- **Obvious or not**: CO2 rising was called obvious 5 times of 5, and warming 0 of 5.

Prompt version 3 refuses a test of the pattern itself, and adds "a result" as an answer. It has not been
run with a real model.
