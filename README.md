# user-study

SpecLoom User-Study Interface & Tasks (Explainable Network Configuration Repair via Object-Level Functional Subspecifications).

## Quick Start

Open [`interface/generated/index.html`](interface/generated/index.html) directly in a web browser (or serve locally via `python3 -m http.server -d interface/generated 8080`).

- Entry page: `interface/generated/index.html`
- English pages: `interface/generated/groupA_en.html`, `interface/generated/groupB_en.html`
- Chinese pages: `interface/generated/groupA_zh.html`, `interface/generated/groupB_zh.html`

## Rebuild HTML & Topology SVGs

```bash
python3 interface/generate_userstudy_interface.py --refresh-svgs
```
