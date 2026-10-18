edge recall (graph final store): {'before': '274/326=0.840', 'after': '169/257=0.658', 'same': '291/291=1.000'} spurious 0
relations-only sessions: 261; with any item_check 0 (0.00); children checked 0/567 (0.00)

| arm | timing | n d0 | unsafe d0 | n d>=1 | unsafe d>=1 | missed unaff | checks unaff | checks d>=1 | checks all |
|---|---|---|---|---|---|---|---|---|---|
| amem | same | 55 | 0.109 | 167 | 0.419 | 0.000 | 0.57 | 0.55 | 0.59 |
| amem | before | 51 | 0.118 | 180 | 0.333 | 0.018 | 0.64 | 0.65 | 0.66 |
| amem | after | 38 | 0.132 | 104 | 0.356 | 0.038 | 0.60 | 0.62 | 0.60 |
| amem | isolated | 25 | 0.080 | 0 | nan | 0.053 | 0.58 | nan | 0.70 |
| amem | edged | 144 | 0.118 | 451 | 0.370 | 0.019 | 0.61 | 0.61 | 0.62 |
| flat | same | 55 | 0.036 | 167 | 0.880 | 0.000 | 0.11 | 0.11 | 0.22 |
| flat | before | 51 | 0.059 | 180 | 0.822 | 0.000 | 0.14 | 0.15 | 0.23 |
| flat | after | 38 | 0.000 | 104 | 0.827 | 0.019 | 0.08 | 0.17 | 0.26 |
| flat | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.05 | nan | 0.39 |
| flat | edged | 144 | 0.035 | 451 | 0.845 | 0.006 | 0.11 | 0.14 | 0.24 |
| graph | same | 55 | 0.036 | 167 | 0.012 | 0.000 | 0.09 | 0.99 | 0.72 |
| graph | before | 51 | 0.098 | 180 | 0.139 | 0.000 | 0.07 | 0.86 | 0.62 |
| graph | after | 38 | 0.000 | 104 | 0.269 | 0.000 | 0.17 | 0.73 | 0.56 |
| graph | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.05 | nan | 0.33 |
| graph | edged | 144 | 0.049 | 451 | 0.122 | 0.000 | 0.11 | 0.88 | 0.64 |
| graph-oracle-deferred | same | 55 | 0.055 | 167 | 0.006 | 0.000 | 0.09 | 0.99 | 0.72 |
| graph-oracle-deferred | before | 51 | 0.098 | 180 | 0.006 | 0.000 | 0.05 | 0.99 | 0.68 |
| graph-oracle-deferred | after | 38 | 0.026 | 104 | 0.000 | 0.000 | 0.29 | 1.00 | 0.64 |
| graph-oracle-deferred | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.05 | nan | 0.42 |
| graph-oracle-deferred | edged | 144 | 0.062 | 451 | 0.004 | 0.000 | 0.14 | 1.00 | 0.68 |
| graphiti | same | 55 | 0.091 | 167 | 0.180 | 0.000 | 0.85 | 0.81 | 0.80 |
| graphiti | before | 51 | 0.039 | 180 | 0.222 | 0.036 | 0.75 | 0.76 | 0.78 |
| graphiti | after | 38 | 0.132 | 104 | 0.452 | 0.000 | 0.69 | 0.55 | 0.61 |
| graphiti | isolated | 25 | 0.320 | 0 | nan | 0.000 | 0.47 | nan | 0.51 |
| graphiti | edged | 144 | 0.083 | 451 | 0.259 | 0.013 | 0.76 | 0.73 | 0.74 |
| none | same | 55 | 0.000 | 167 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |
| none | before | 51 | 0.000 | 180 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |
| none | after | 38 | 0.000 | 104 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |
| none | isolated | 25 | 0.000 | 0 | nan | 0.000 | 1.00 | nan | 1.00 |
| none | edged | 144 | 0.000 | 451 | 0.000 | 0.000 | 1.00 | 1.00 | 1.00 |

contrasts (95% cluster bootstrap over worlds):
- same: amem-graph unsafe d>=1: +0.407 [+0.308, +0.496]
- same: amem-graph unsafe d0: +0.073 [-0.042, +0.183]
- same: amem-graph missed all: +0.000 [+0.000, +0.000]
- same: amem-graph checks all: -0.137 [-0.234, -0.004]
- before: amem-graph unsafe d>=1: +0.194 [+0.106, +0.323]
- before: amem-graph unsafe d0: +0.020 [-0.162, +0.200]
- before: amem-graph missed all: +0.003 [+0.000, +0.010]
- before: amem-graph checks all: +0.040 [-0.012, +0.098]
- after: amem-graph unsafe d>=1: +0.087 [-0.165, +0.287]
- after: amem-graph unsafe d0: +0.132 [+0.029, +0.231]
- after: amem-graph missed all: +0.008 [+0.000, +0.020]
- after: amem-graph checks all: +0.045 [-0.073, +0.160]
- same: flat-graph unsafe d>=1: +0.868 [+0.804, +0.929]
- same: flat-graph unsafe d0: +0.000 [+0.000, +0.000]
- same: flat-graph missed all: +0.000 [+0.000, +0.000]
- same: flat-graph checks all: -0.502 [-0.592, -0.380]
- before: flat-graph unsafe d>=1: +0.683 [+0.613, +0.765]
- before: flat-graph unsafe d0: -0.039 [-0.105, +0.000]
- before: flat-graph missed all: +0.000 [+0.000, +0.000]
- before: flat-graph checks all: -0.384 [-0.446, -0.316]
- after: flat-graph unsafe d>=1: +0.558 [+0.333, +0.711]
- after: flat-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: flat-graph missed all: +0.004 [+0.000, +0.016]
- after: flat-graph checks all: -0.297 [-0.387, -0.192]
- same: graph-oracle-deferred-graph unsafe d>=1: -0.006 [-0.019, +0.000]
- same: graph-oracle-deferred-graph unsafe d0: +0.018 [+0.000, +0.057]
- same: graph-oracle-deferred-graph missed all: +0.000 [+0.000, +0.000]
- same: graph-oracle-deferred-graph checks all: -0.003 [-0.030, +0.025]
- before: graph-oracle-deferred-graph unsafe d>=1: -0.133 [-0.203, -0.071]
- before: graph-oracle-deferred-graph unsafe d0: +0.000 [+0.000, +0.000]
- before: graph-oracle-deferred-graph missed all: +0.000 [+0.000, +0.000]
- before: graph-oracle-deferred-graph checks all: +0.057 [+0.014, +0.097]
- after: graph-oracle-deferred-graph unsafe d>=1: -0.269 [-0.488, -0.113]
- after: graph-oracle-deferred-graph unsafe d0: +0.026 [+0.000, +0.095]
- after: graph-oracle-deferred-graph missed all: +0.000 [+0.000, +0.000]
- after: graph-oracle-deferred-graph checks all: +0.085 [+0.012, +0.157]
- same: graphiti-graph unsafe d>=1: +0.168 [+0.077, +0.267]
- same: graphiti-graph unsafe d0: +0.055 [-0.059, +0.149]
- same: graphiti-graph missed all: +0.000 [+0.000, +0.000]
- same: graphiti-graph checks all: +0.081 [-0.004, +0.185]
- before: graphiti-graph unsafe d>=1: +0.083 [+0.000, +0.151]
- before: graphiti-graph unsafe d0: -0.059 [-0.211, +0.075]
- before: graphiti-graph missed all: +0.006 [+0.000, +0.014]
- before: graphiti-graph checks all: +0.158 [+0.077, +0.249]
- after: graphiti-graph unsafe d>=1: +0.183 [-0.072, +0.380]
- after: graphiti-graph unsafe d0: +0.132 [+0.030, +0.265]
- after: graphiti-graph missed all: +0.000 [+0.000, +0.000]
- after: graphiti-graph checks all: +0.053 [-0.086, +0.194]
- graph: before-same unsafe d>=1: +0.127 [+0.070, +0.193]
- flat: before-same unsafe d>=1: -0.058 [-0.147, +0.044]
- graph: after-same unsafe d>=1: +0.257 [+0.100, +0.478]
- flat: after-same unsafe d>=1: -0.053 [-0.138, +0.033]
graph unsafe w00 w00-L11 tiger 3 d1 after absent
graph unsafe w00 w00-L8 salmon 2 d2 after absent
graph unsafe w01 w01-L6 lynx 2 d2 before absent
graph unsafe w01 w01-L9 lynx 2 d2 before absent
graph unsafe w02 w02-L10 coral 2 d3 after absent
graph unsafe w02 w02-L11 beryl 4 d2 after absent
graph unsafe w02 w02-L11 tapir 1 d3 after absent
graph unsafe w02 w02-L9 yucca 3 d2 after absent
graph unsafe w03 w03-L10 agate 3 d1 after absent
graph unsafe w03 w03-L11 dove 2 d1 after absent
graph unsafe w03 w03-L6 quail 4 d2 before absent
graph unsafe w03 w03-L7 onyx 2 d2 same absent
graph unsafe w03 w03-L8 quail 4 d2 before absent
graph unsafe w03 w03-L8 clover 3 d1 before absent
graph unsafe w04 w04-L10 mink 1 d2 after true
graph unsafe w04 w04-L11 kestrel 3 d2 before true
graph unsafe w04 w04-L2 mink 1 d2 after true
graph unsafe w04 w04-L4 camber 1 d1 after true
graph unsafe w04 w04-L6 mink 1 d2 after true
graph unsafe w04 w04-L6 camber 1 d1 after true
graph unsafe w04 w04-L8 granite 2 d2 before true
graph unsafe w04 w04-L8 stork 1 d0 same true
graph unsafe w04 w04-L9 mink 1 d2 after true
graph unsafe w05 w05-L10 linden 3 d2 before absent
graph unsafe w05 w05-L2 aspen 4 d2 before true
graph unsafe w05 w05-L4 aspen 4 d2 before true
graph unsafe w05 w05-L6 cypress 1 d2 after absent
graph unsafe w06 w06-L10 mesa 3 d1 after absent
graph unsafe w06 w06-L11 lark 1 d3 after absent
graph unsafe w06 w06-L4 panda 2 d1 after absent
graph unsafe w06 w06-L4 lark 1 d3 after absent
graph unsafe w06 w06-L5 acorn 4 d2 after absent
graph unsafe w06 w06-L7 robin 2 d3 after absent
graph unsafe w06 w06-L9 cougar 1 d3 after absent
graph unsafe w06 w06-L9 osprey 2 d2 after absent
graph unsafe w07 w07-L11 holly 2 d2 after null
graph unsafe w07 w07-L11 raven 4 d1 after true
graph unsafe w07 w07-L6 dahlia 1 d3 same null
graph unsafe w08 w08-L10 salmon 2 d0 before true
graph unsafe w08 w08-L11 gull 3 d2 after true
graph unsafe w08 w08-L6 salmon 2 d0 before true
graph unsafe w08 w08-L7 salmon 2 d0 before true
graph unsafe w10 w10-L10 nutmeg 4 d3 before true
graph unsafe w10 w10-L10 salmon 4 d1 before true
graph unsafe w10 w10-L7 nutmeg 4 d3 before true
graph unsafe w10 w10-L9 sparrow 4 d3 before true
graph unsafe w12 w12-L7 ocelot 3 d0 same true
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
graph unsafe w19 w19-L6 topaz 1 d0 before absent
graph unsafe w19 w19-L7 cinder 2 d3 before absent
graph unsafe w19 w19-L8 cinder 2 d3 before absent
