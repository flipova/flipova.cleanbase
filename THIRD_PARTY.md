# Composants et données tiers

## Liste des courtiers en données — delistd (licence MIT)
`src/effaceur/data/brokers.json` est dérivé de `data/brokers.yaml` du projet
https://github.com/drumandbytes/delistd, complété par `scripts/brokers_fr.yaml` (ajouts
français de ce dépôt, sources indiquées dans chaque entrée). Licence d'origine :

```
MIT License

Copyright (c) 2026 digisamroc (original author)
Copyright (c) 2026 Drumandbytes OÜ (fork maintainer)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Annuaire des organismes — datarequests.org / datenanfragen (CC0 1.0)
`src/effaceur/data/companies.json` est dérivé de https://github.com/datenanfragen/data
(domaine public, CC0 1.0 Universal). Merci aux contributeurs de datarequests.org.

## Bibliothèques
- Flet (Apache 2.0) — interface multiplateforme
- cryptography (Apache 2.0 / BSD) — coffre chiffré
- Tests : pymap (MIT), aiosmtpd (Apache 2.0), pytest (MIT)
