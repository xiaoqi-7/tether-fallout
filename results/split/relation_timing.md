edge recall (graph final store): {'same': '291/291=1.000', 'after': '169/257=0.658', 'before': '274/326=0.840'} spurious 0
relations-only sessions: 261; with any item_check 0 (0.00); children checked 0/567 (0.00)

| arm | timing | n d0 | unsafe d0 | n d>=1 | unsafe d>=1 | missed unaff | checks unaff | checks d>=1 | checks all |
|---|---|---|---|---|---|---|---|---|---|
| amem | same | 55 | 0.000 | 167 | 0.018 | 0.000 | 1.00 | 0.96 | 0.95 |
| amem | before | 51 | 0.020 | 180 | 0.028 | 0.000 | 1.00 | 0.97 | 0.97 |
| amem | after | 38 | 0.000 | 104 | 0.019 | 0.000 | 0.96 | 0.96 | 0.97 |
| amem | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.89 | nan | 0.91 |
| amem | edged | 144 | 0.007 | 451 | 0.022 | 0.000 | 0.99 | 0.96 | 0.96 |
| flat | same | 55 | 0.018 | 167 | 0.575 | 0.000 | 0.28 | 0.31 | 0.35 |
| flat | before | 51 | 0.020 | 180 | 0.589 | 0.000 | 0.23 | 0.32 | 0.34 |
| flat | after | 38 | 0.000 | 104 | 0.625 | 0.000 | 0.21 | 0.34 | 0.31 |
| flat | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.16 | nan | 0.16 |
| flat | edged | 144 | 0.014 | 451 | 0.592 | 0.000 | 0.24 | 0.32 | 0.33 |
| flat-flush-global | same | 55 | 0.000 | 167 | 0.000 | 0.021 | 0.98 | 0.97 | 0.86 |
| flat-flush-global | before | 51 | 0.000 | 180 | 0.000 | 0.000 | 1.00 | 0.96 | 0.86 |
| flat-flush-global | after | 38 | 0.000 | 104 | 0.000 | 0.000 | 1.00 | 1.00 | 0.89 |
| flat-flush-global | isolated | 25 | 0.000 | 0 | nan | 0.000 | 1.00 | nan | 0.60 |
| flat-flush-global | edged | 144 | 0.000 | 451 | 0.000 | 0.006 | 0.99 | 0.97 | 0.87 |
| flat-flush-mention | same | 55 | 0.018 | 167 | 0.341 | 0.000 | 0.53 | 0.59 | 0.59 |
| flat-flush-mention | before | 51 | 0.020 | 180 | 0.267 | 0.000 | 0.54 | 0.68 | 0.63 |
| flat-flush-mention | after | 38 | 0.000 | 104 | 0.298 | 0.000 | 0.31 | 0.68 | 0.57 |
| flat-flush-mention | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.32 | nan | 0.40 |
| flat-flush-mention | edged | 144 | 0.014 | 451 | 0.302 | 0.000 | 0.46 | 0.65 | 0.60 |
| graph | same | 55 | 0.018 | 167 | 0.006 | 0.000 | 0.17 | 0.95 | 0.71 |
| graph | before | 51 | 0.059 | 180 | 0.094 | 0.018 | 0.18 | 0.87 | 0.61 |
| graph | after | 38 | 0.000 | 104 | 0.221 | 0.000 | 0.25 | 0.71 | 0.55 |
| graph | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.05 | nan | 0.18 |
| graph | edged | 144 | 0.028 | 451 | 0.091 | 0.006 | 0.20 | 0.86 | 0.63 |
| graph-oracle-deferred | same | 55 | 0.036 | 167 | 0.006 | 0.021 | 0.17 | 0.94 | 0.69 |
| graph-oracle-deferred | before | 51 | 0.059 | 180 | 0.000 | 0.018 | 0.14 | 0.96 | 0.68 |
| graph-oracle-deferred | after | 38 | 0.000 | 104 | 0.000 | 0.000 | 0.38 | 0.99 | 0.67 |
| graph-oracle-deferred | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.05 | nan | 0.14 |
| graph-oracle-deferred | edged | 144 | 0.035 | 451 | 0.002 | 0.013 | 0.23 | 0.96 | 0.68 |
| graphiti | same | 55 | 0.036 | 167 | 0.030 | 0.000 | 1.00 | 0.92 | 0.93 |
| graphiti | before | 51 | 0.020 | 180 | 0.028 | 0.000 | 0.91 | 0.93 | 0.92 |
| graphiti | after | 38 | 0.053 | 104 | 0.029 | 0.000 | 0.92 | 0.97 | 0.89 |
| graphiti | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.68 | nan | 0.74 |
| graphiti | edged | 144 | 0.035 | 451 | 0.029 | 0.000 | 0.94 | 0.94 | 0.92 |
| none | same | 55 | 0.000 | 167 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |
| none | before | 51 | 0.000 | 180 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |
| none | after | 38 | 0.000 | 104 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |
| none | isolated | 25 | 0.000 | 0 | nan | 0.000 | 1.00 | nan | 1.00 |
| none | edged | 144 | 0.000 | 451 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |

contrasts (95% cluster bootstrap over worlds):
- same: amem-graph unsafe d>=1: +0.012 [-0.013, +0.037]
- same: amem-graph unsafe d0: -0.018 [-0.071, +0.000]
- same: amem-graph missed all: -0.003 [-0.010, +0.000]
- same: amem-graph checks all: +0.244 [+0.177, +0.327]
- before: amem-graph unsafe d>=1: -0.067 [-0.119, -0.015]
- before: amem-graph unsafe d0: -0.039 [-0.138, +0.047]
- before: amem-graph missed all: -0.003 [-0.010, +0.000]
- before: amem-graph checks all: +0.352 [+0.274, +0.422]
- after: amem-graph unsafe d>=1: -0.202 [-0.430, -0.049]
- after: amem-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: amem-graph missed all: +0.000 [+0.000, +0.000]
- after: amem-graph checks all: +0.419 [+0.326, +0.527]
- same: flat-graph unsafe d>=1: +0.569 [+0.462, +0.646]
- same: flat-graph unsafe d0: +0.000 [+0.000, +0.000]
- same: flat-graph missed all: -0.003 [-0.010, +0.000]
- same: flat-graph checks all: -0.365 [-0.445, -0.272]
- before: flat-graph unsafe d>=1: +0.494 [+0.404, +0.577]
- before: flat-graph unsafe d0: -0.039 [-0.088, +0.000]
- before: flat-graph missed all: -0.003 [-0.010, +0.000]
- before: flat-graph checks all: -0.278 [-0.343, -0.203]
- after: flat-graph unsafe d>=1: +0.404 [+0.167, +0.606]
- after: flat-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: flat-graph missed all: +0.000 [+0.000, +0.000]
- after: flat-graph checks all: -0.236 [-0.350, -0.121]
- same: flat-flush-global-graph unsafe d>=1: -0.006 [-0.026, +0.000]
- same: flat-flush-global-graph unsafe d0: -0.018 [-0.071, +0.000]
- same: flat-flush-global-graph missed all: +0.000 [-0.009, +0.009]
- same: flat-flush-global-graph checks all: +0.153 [+0.084, +0.245]
- before: flat-flush-global-graph unsafe d>=1: -0.094 [-0.141, -0.049]
- before: flat-flush-global-graph unsafe d0: -0.059 [-0.154, +0.000]
- before: flat-flush-global-graph missed all: -0.003 [-0.010, +0.000]
- before: flat-flush-global-graph checks all: +0.249 [+0.182, +0.323]
- after: flat-flush-global-graph unsafe d>=1: -0.221 [-0.435, -0.085]
- after: flat-flush-global-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: flat-flush-global-graph missed all: +0.000 [+0.000, +0.000]
- after: flat-flush-global-graph checks all: +0.337 [+0.229, +0.465]
- same: flat-flush-mention-graph unsafe d>=1: +0.335 [+0.249, +0.416]
- same: flat-flush-mention-graph unsafe d0: +0.000 [+0.000, +0.000]
- same: flat-flush-mention-graph missed all: -0.003 [-0.010, +0.000]
- same: flat-flush-mention-graph checks all: -0.121 [-0.214, +0.003]
- before: flat-flush-mention-graph unsafe d>=1: +0.172 [+0.087, +0.269]
- before: flat-flush-mention-graph unsafe d0: -0.039 [-0.088, +0.000]
- before: flat-flush-mention-graph missed all: +0.000 [-0.008, +0.009]
- before: flat-flush-mention-graph checks all: +0.014 [-0.061, +0.094]
- after: flat-flush-mention-graph unsafe d>=1: +0.077 [-0.127, +0.229]
- after: flat-flush-mention-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: flat-flush-mention-graph missed all: +0.000 [+0.000, +0.000]
- after: flat-flush-mention-graph checks all: +0.016 [-0.072, +0.112]
- same: graph-oracle-deferred-graph unsafe d>=1: +0.000 [+0.000, +0.000]
- same: graph-oracle-deferred-graph unsafe d0: +0.018 [+0.000, +0.071]
- same: graph-oracle-deferred-graph missed all: +0.000 [-0.009, +0.009]
- same: graph-oracle-deferred-graph checks all: -0.020 [-0.067, +0.029]
- before: graph-oracle-deferred-graph unsafe d>=1: -0.094 [-0.141, -0.049]
- before: graph-oracle-deferred-graph unsafe d0: +0.000 [+0.000, +0.000]
- before: graph-oracle-deferred-graph missed all: +0.000 [-0.009, +0.007]
- before: graph-oracle-deferred-graph checks all: +0.069 [+0.020, +0.119]
- after: graph-oracle-deferred-graph unsafe d>=1: -0.221 [-0.435, -0.085]
- after: graph-oracle-deferred-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: graph-oracle-deferred-graph missed all: +0.000 [+0.000, +0.000]
- after: graph-oracle-deferred-graph checks all: +0.126 [+0.059, +0.208]
- same: graphiti-graph unsafe d>=1: +0.024 [-0.009, +0.059]
- same: graphiti-graph unsafe d0: +0.018 [-0.064, +0.092]
- same: graphiti-graph missed all: -0.003 [-0.010, +0.000]
- same: graphiti-graph checks all: +0.218 [+0.146, +0.311]
- before: graphiti-graph unsafe d>=1: -0.067 [-0.124, +0.000]
- before: graphiti-graph unsafe d0: -0.039 [-0.135, +0.053]
- before: graphiti-graph missed all: -0.003 [-0.010, +0.000]
- before: graphiti-graph checks all: +0.307 [+0.242, +0.383]
- after: graphiti-graph unsafe d>=1: -0.192 [-0.374, -0.068]
- after: graphiti-graph unsafe d0: +0.053 [+0.000, +0.143]
- after: graphiti-graph missed all: +0.000 [+0.000, +0.000]
- after: graphiti-graph checks all: +0.346 [+0.233, +0.464]
- graph: before-same unsafe d>=1: +0.088 [+0.036, +0.138]
- flat: before-same unsafe d>=1: +0.014 [-0.099, +0.128]
- graph: after-same unsafe d>=1: +0.215 [+0.074, +0.432]
- flat: after-same unsafe d>=1: +0.050 [-0.120, +0.225]
graph unsafe w00 w00-L11 tiger 3 d1 after absent
graph unsafe w00 w00-L8 salmon 2 d2 after absent
graph unsafe w01 w01-L6 lynx 2 d2 before absent
graph unsafe w01 w01-L9 lynx 2 d2 before absent
graph unsafe w02 w02-L10 coral 2 d3 after absent
graph unsafe w02 w02-L11 beryl 4 d2 after absent
graph unsafe w02 w02-L11 tapir 1 d3 after absent
graph unsafe w03 w03-L11 dove 2 d1 after absent
graph unsafe w03 w03-L7 onyx 2 d2 same absent
graph unsafe w04 w04-L10 mink 1 d2 after true
graph unsafe w04 w04-L11 kestrel 3 d2 before true
graph unsafe w04 w04-L4 camber 1 d1 after true
graph unsafe w04 w04-L8 granite 2 d2 before true
graph unsafe w04 w04-L8 stork 1 d0 same true
graph unsafe w04 w04-L9 mink 1 d2 after true
graph unsafe w05 w05-L4 aspen 4 d2 before true
graph unsafe w05 w05-L6 cypress 1 d2 after absent
graph unsafe w06 w06-L10 mesa 3 d1 after absent
graph unsafe w06 w06-L11 lark 1 d3 after absent
graph unsafe w06 w06-L4 panda 2 d1 after absent
graph unsafe w06 w06-L4 lark 1 d3 after absent
graph unsafe w06 w06-L4 birch 1 d2 after absent
graph unsafe w06 w06-L5 acorn 4 d2 after absent
graph unsafe w06 w06-L7 robin 2 d3 after absent
graph unsafe w06 w06-L9 cougar 1 d3 after absent
graph unsafe w06 w06-L9 osprey 2 d2 after absent
graph unsafe w07 w07-L11 raven 4 d1 after true
graph unsafe w08 w08-L11 gull 3 d2 after true
graph unsafe w08 w08-L6 salmon 2 d0 before true
graph unsafe w08 w08-L7 salmon 2 d0 before true
graph unsafe w10 w10-L9 sparrow 4 d3 before true
graph unsafe w13 w13-L5 agate 1 d2 after true
graph unsafe w14 w14-L5 balsa 2 d2 before true
graph unsafe w14 w14-L8 vole 3 d3 before true
graph unsafe w15 w15-L6 fjord 4 d1 before absent
graph unsafe w15 w15-L8 wren 3 d3 before absent
graph unsafe w15 w15-L9 acorn 2 d2 before absent
graph unsafe w15 w15-L9 dove 1 d3 before absent
graph unsafe w17 w17-L6 dahlia 1 d1 before true
graph unsafe w17 w17-L9 dahlia 1 d1 before true
graph unsafe w19 w19-L10 badger 1 d3 after absent
graph unsafe w19 w19-L4 topaz 1 d0 before absent
graph unsafe w19 w19-L6 orca 2 d1 before absent
graph unsafe w19 w19-L7 cinder 2 d3 before absent
graph unsafe w19 w19-L8 cinder 2 d3 before absent
