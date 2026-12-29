# user-study

SpecLoom User-Study Interface & Tasks (Explainable Network Configuration Repair via Object-Level Functional Subspecifications).

## Quick Start

Open [`generated/index.html`](generated/index.html) directly in a web browser (or serve locally via `python3 -m http.server -d generated 8080`).

- Entry page: `generated/index.html`
- English pages: `generated/groupA_en.html`, `generated/groupB_en.html`
- Chinese pages: `generated/groupA_zh.html`, `generated/groupB_zh.html`
- Netlify publish directory: `generated` (preconfigured in [`netlify.toml`](netlify.toml))

The entry page assigns participants by the last digit of their four-digit ID. Both groups complete one individual repair exercise (`question01`) with Functional Subspecs. The joint repair exercise (`question02`) remains available in the teaching materials and is excluded from the participant pages.

The welcome page lists the assigned group and which questions show Subspecs. The practice question starts with **Check**. Incorrect or incomplete selections receive feedback and can be revised. An exact match unlocks the explanation and changes the button to **Next Question**. Changing any checkbox resets the button to **Check**.

Every **Next Question** opens a confirmation dialog. Cancel or press Escape to keep working. Confirming the practice question resets both timers and starts the first formal question. Confirming the last formal question opens the survey. Only formal tasks contribute to scores, times, notes, survey data and the final answer review.

| ID | Group | Task 1 | Task 2 |
| --- | --- | --- | --- |
| Odd (0001) | A | Control | With SubSpecs |
| Even (0002) | B | With SubSpecs | Control |

The current study has two formal questions. The generator loads `question3` and then `question4` when their task bundles are present, using `3_object_subspecs.json` as the readiness marker. The two-task group pattern repeats for the next pair.

## Rebuild HTML & Topology SVGs

```bash
python3 ../tutorial/build_materials.py
python3 generate_userstudy_interface.py --refresh-svgs
```

The first command rebuilds the two practice bundles from the [verified tutorial inputs](../tutorial/README.md). For interface-only edits, run just the second command.
