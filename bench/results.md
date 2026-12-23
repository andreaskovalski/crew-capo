# Solo vs crew

| task | variant | pass | $ (API eq.) | turns | sec | subagents | models |
|---|---|---|---|---|---|---|---|
| S | solo | yes | 0.081 | 5 | 7 | - | sonnet $0.081 |
| S | crew | yes | 0.0905 | 5 | 8 | - | sonnet $0.0905 |
| M | solo | yes | 0.0976 | 7 | 11 | - | sonnet $0.0976 |
| M | crew | yes | 0.105 | 7 | 11 | - | sonnet $0.105 |
| L | solo | yes | 0.1256 | 5 | 14 | - | sonnet $0.1256 |
| L | crew | yes | 0.1367 | 7 | 15 | - | sonnet $0.1367 |
| X | solo | yes | 0.1222 | 6 | 15 | - | sonnet $0.1222 |
| X | crew | yes | 0.2169 | 24 | 35 | - | sonnet $0.2169 |
| X | crew-hint | yes | 0.1503 | 1 | 63 | crew-capo:doc-reader×1 | sonnet $0.1413, haiku $0.009 |
| X | solo | yes | 0.1866 | 9 | 20 | - | sonnet $0.1866 |
| X | crew | yes | 0.136 | 8 | 20 | - | sonnet $0.136 |
| X | solo | yes | 0.1399 | 7 | 19 | - | sonnet $0.1399 |
| X | crew | yes | 0.2131 | 21 | 30 | - | sonnet $0.2131 |
| X | solo | yes | 0.1244 | 6 | 16 | - | sonnet $0.1244 |
| X | crew | yes | 0.2223 | 1 | 46 | crew-capo:doc-reader×1 | sonnet $0.2138, haiku $0.0085 |
| X | crew-short | yes | 0.1294 | 6 | 17 | - | sonnet $0.1294 |
| X | crew-off | yes | 0.1477 | 8 | 21 | - | sonnet $0.1477 |
| X | crew-short | yes | 0.135 | 6 | 17 | - | sonnet $0.135 |
| X | crew-off | yes | 0.1263 | 6 | 17 | - | sonnet $0.1263 |
| X | crew-short | yes | 0.1353 | 8 | 19 | - | sonnet $0.1353 |
| X | crew-off | yes | 0.132 | 8 | 19 | - | sonnet $0.132 |
