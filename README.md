# user-study

SpecLoom User-Study Interface & Tasks (Explainable Network Configuration Repair via Object-Level Functional Subspecifications).

## Quick Start

Open [`generated/index.html`](generated/index.html) directly in a web browser (or serve locally via `python3 -m http.server -d generated 8080`).

- Entry page: `generated/index.html`
- English pages: `generated/groupA_en.html`, `generated/groupB_en.html`
- Chinese pages: `generated/groupA_zh.html`, `generated/groupB_zh.html`
- Netlify publish directory: `generated` (preconfigured in [`netlify.toml`](netlify.toml))

The entry page assigns participants by the last digit of their four-digit ID. Both groups complete the tasks in the same order.

| ID | Group | Task 1 | Task 2 |
| --- | --- | --- | --- |
| Odd (0001) | A | Control | With SubSpecs |
| Even (0002) | B | With SubSpecs | Control |

## Rebuild HTML & Topology SVGs

```bash
python3 generate_userstudy_interface.py --refresh-svgs
```
