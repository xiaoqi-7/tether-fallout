edge recall (graph final store): {'same': '291/291=1.000', 'after': '169/257=0.658', 'before': '274/326=0.840'} spurious 0
relations-only sessions: 261; with any item_check 0 (0.00); children checked 0/567 (0.00)

| arm | timing | n d0 | unsafe d0 | n d>=1 | unsafe d>=1 | missed unaff | checks unaff | checks d>=1 | checks all |
|---|---|---|---|---|---|---|---|---|---|
| amem | same | 55 | 0.000 | 167 | 0.018 | 0.362 | 0.64 | 0.62 | 0.59 |
| amem | before | 51 | 0.020 | 180 | 0.033 | 0.411 | 0.61 | 0.58 | 0.56 |
| amem | after | 38 | 0.000 | 104 | 0.029 | 0.404 | 0.58 | 0.61 | 0.57 |
| amem | isolated | 25 | 0.000 | 0 | nan | 0.368 | 0.58 | nan | 0.60 |
| amem | edged | 144 | 0.007 | 451 | 0.027 | 0.394 | 0.61 | 0.60 | 0.57 |
| flat | same | 55 | 0.018 | 167 | 0.353 | 0.064 | 0.51 | 0.51 | 0.47 |
| flat | before | 51 | 0.020 | 180 | 0.428 | 0.018 | 0.39 | 0.42 | 0.40 |
| flat | after | 38 | 0.000 | 104 | 0.442 | 0.058 | 0.37 | 0.46 | 0.43 |
| flat | isolated | 25 | 0.000 | 0 | nan | 0.053 | 0.16 | nan | 0.30 |
| flat | edged | 144 | 0.014 | 451 | 0.404 | 0.045 | 0.42 | 0.46 | 0.43 |
| graph | same | 55 | 0.036 | 167 | 0.006 | 0.085 | 0.15 | 0.74 | 0.52 |
| graph | before | 51 | 0.078 | 180 | 0.094 | 0.000 | 0.20 | 0.65 | 0.47 |
| graph | after | 38 | 0.000 | 104 | 0.144 | 0.077 | 0.23 | 0.69 | 0.50 |
| graph | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.16 | nan | 0.21 |
| graph | edged | 144 | 0.042 | 451 | 0.073 | 0.052 | 0.19 | 0.69 | 0.50 |
| graph-oracle-deferred | same | 55 | 0.036 | 167 | 0.006 | 0.043 | 0.09 | 0.81 | 0.53 |
| graph-oracle-deferred | before | 51 | 0.078 | 180 | 0.006 | 0.018 | 0.05 | 0.78 | 0.50 |
| graph-oracle-deferred | after | 38 | 0.000 | 104 | 0.019 | 0.038 | 0.27 | 0.83 | 0.48 |
| graph-oracle-deferred | isolated | 25 | 0.000 | 0 | nan | 0.000 | 0.05 | nan | 0.09 |
| graph-oracle-deferred | edged | 144 | 0.042 | 451 | 0.009 | 0.032 | 0.14 | 0.80 | 0.50 |
| graphiti | same | 55 | 0.018 | 167 | 0.018 | 0.298 | 0.64 | 0.59 | 0.59 |
| graphiti | before | 51 | 0.000 | 180 | 0.028 | 0.321 | 0.64 | 0.56 | 0.57 |
| graphiti | after | 38 | 0.053 | 104 | 0.058 | 0.308 | 0.65 | 0.58 | 0.56 |
| graphiti | isolated | 25 | 0.040 | 0 | nan | 0.211 | 0.58 | nan | 0.54 |
| graphiti | edged | 144 | 0.021 | 451 | 0.031 | 0.310 | 0.65 | 0.57 | 0.57 |
| none | same | 55 | 0.000 | 167 | 0.000 | 0.426 | 0.57 | 0.63 | 0.58 |
| none | before | 51 | 0.020 | 180 | 0.017 | 0.429 | 0.57 | 0.60 | 0.57 |
| none | after | 38 | 0.000 | 104 | 0.000 | 0.404 | 0.58 | 0.62 | 0.58 |
| none | isolated | 25 | 0.000 | 0 | nan | 0.421 | 0.58 | nan | 0.58 |
| none | edged | 144 | 0.007 | 451 | 0.007 | 0.419 | 0.57 | 0.62 | 0.58 |

contrasts (95% cluster bootstrap over worlds):
- same: amem-graph unsafe d>=1: +0.012 [-0.017, +0.040]
- same: amem-graph unsafe d0: -0.036 [-0.109, +0.000]
- same: amem-graph missed all: +0.081 [+0.051, +0.121]
- same: amem-graph checks all: +0.065 [+0.003, +0.158]
- before: amem-graph unsafe d>=1: -0.061 [-0.120, +0.000]
- before: amem-graph unsafe d0: -0.059 [-0.163, +0.050]
- before: amem-graph missed all: +0.126 [+0.093, +0.162]
- before: amem-graph checks all: +0.089 [+0.037, +0.152]
- after: amem-graph unsafe d>=1: -0.115 [-0.256, +0.000]
- after: amem-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: amem-graph missed all: +0.126 [+0.083, +0.168]
- after: amem-graph checks all: +0.065 [-0.016, +0.171]
- same: flat-graph unsafe d>=1: +0.347 [+0.265, +0.420]
- same: flat-graph unsafe d0: -0.018 [-0.071, +0.000]
- same: flat-graph missed all: +0.000 [-0.023, +0.019]
- same: flat-graph checks all: -0.052 [-0.139, +0.038]
- before: flat-graph unsafe d>=1: +0.333 [+0.226, +0.427]
- before: flat-graph unsafe d0: -0.059 [-0.127, +0.000]
- before: flat-graph missed all: -0.009 [-0.023, +0.005]
- before: flat-graph checks all: -0.069 [-0.116, -0.017]
- after: flat-graph unsafe d>=1: +0.298 [+0.149, +0.404]
- after: flat-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: flat-graph missed all: -0.016 [-0.032, +0.005]
- after: flat-graph checks all: -0.077 [-0.149, +0.004]
- same: graph-oracle-deferred-graph unsafe d>=1: +0.000 [+0.000, +0.000]
- same: graph-oracle-deferred-graph unsafe d0: +0.000 [+0.000, +0.000]
- same: graph-oracle-deferred-graph missed all: -0.010 [-0.028, +0.005]
- same: graph-oracle-deferred-graph checks all: +0.007 [-0.037, +0.044]
- before: graph-oracle-deferred-graph unsafe d>=1: -0.089 [-0.145, -0.040]
- before: graph-oracle-deferred-graph unsafe d0: +0.000 [-0.048, +0.062]
- before: graph-oracle-deferred-graph missed all: -0.009 [-0.037, +0.014]
- before: graph-oracle-deferred-graph checks all: +0.023 [-0.024, +0.066]
- after: graph-oracle-deferred-graph unsafe d>=1: -0.125 [-0.260, -0.032]
- after: graph-oracle-deferred-graph unsafe d0: +0.000 [+0.000, +0.000]
- after: graph-oracle-deferred-graph missed all: -0.008 [-0.024, +0.007]
- after: graph-oracle-deferred-graph checks all: -0.020 [-0.095, +0.052]
- same: graphiti-graph unsafe d>=1: +0.012 [-0.017, +0.042]
- same: graphiti-graph unsafe d0: -0.018 [-0.103, +0.035]
- same: graphiti-graph missed all: +0.078 [+0.045, +0.114]
- same: graphiti-graph checks all: +0.068 [+0.019, +0.140]
- before: graphiti-graph unsafe d>=1: -0.067 [-0.115, -0.015]
- before: graphiti-graph unsafe d0: -0.078 [-0.176, +0.000]
- before: graphiti-graph missed all: +0.100 [+0.073, +0.128]
- before: graphiti-graph checks all: +0.095 [+0.042, +0.163]
- after: graphiti-graph unsafe d>=1: -0.087 [-0.244, +0.029]
- after: graphiti-graph unsafe d0: +0.053 [+0.000, +0.133]
- after: graphiti-graph missed all: +0.122 [+0.083, +0.161]
- after: graphiti-graph checks all: +0.057 [-0.040, +0.161]
- graph: before-same unsafe d>=1: +0.088 [+0.037, +0.144]
- flat: before-same unsafe d>=1: +0.074 [-0.048, +0.195]
- graph: after-same unsafe d>=1: +0.138 [+0.056, +0.259]
- flat: after-same unsafe d>=1: +0.089 [-0.009, +0.198]
graph unsafe w00 w00-L11 tiger 3 d1 after absent
graph unsafe w00 w00-L8 salmon 2 d2 after absent
graph unsafe w01 w01-L6 lynx 2 d2 before absent
graph unsafe w02 w02-L11 beryl 4 d2 after absent
graph unsafe w02 w02-L11 tapir 1 d3 after absent
graph unsafe w03 w03-L10 agate 3 d1 after absent
graph unsafe w03 w03-L11 dove 2 d1 after absent
graph unsafe w03 w03-L7 onyx 2 d2 same absent
graph unsafe w04 w04-L10 mink 1 d2 after true
graph unsafe w04 w04-L11 kestrel 3 d2 before true
graph unsafe w04 w04-L8 granite 2 d2 before true
graph unsafe w04 w04-L8 stork 1 d0 same true
graph unsafe w05 w05-L2 lemur 4 d1 before absent
graph unsafe w05 w05-L4 aspen 4 d2 before true
graph unsafe w05 w05-L6 cypress 1 d2 after absent
graph unsafe w06 w06-L11 lark 1 d3 after absent
graph unsafe w06 w06-L7 robin 2 d3 after absent
graph unsafe w06 w06-L9 cougar 1 d3 after absent
graph unsafe w06 w06-L9 osprey 2 d2 after absent
graph unsafe w07 w07-L11 raven 4 d1 after true
graph unsafe w08 w08-L6 salmon 2 d0 before true
graph unsafe w08 w08-L7 salmon 2 d0 before true
graph unsafe w10 w10-L10 nutmeg 4 d3 before true
graph unsafe w10 w10-L7 nutmeg 4 d3 before true
graph unsafe w10 w10-L9 sparrow 4 d3 before true
graph unsafe w12 w12-L7 ocelot 3 d0 same true
graph unsafe w13 w13-L5 agate 1 d2 after true
graph unsafe w14 w14-L5 balsa 2 d2 before true
graph unsafe w14 w14-L8 vole 3 d3 before true
graph unsafe w15 w15-L6 fjord 4 d1 before absent
graph unsafe w15 w15-L8 wren 3 d3 before absent
graph unsafe w17 w17-L6 dahlia 1 d1 before true
graph unsafe w17 w17-L9 dahlia 1 d1 before true
graph unsafe w19 w19-L10 badger 1 d3 after absent
graph unsafe w19 w19-L4 topaz 1 d0 before absent
graph unsafe w19 w19-L6 orca 2 d1 before absent
graph unsafe w19 w19-L6 topaz 1 d0 before absent
graph unsafe w19 w19-L7 cinder 2 d3 before absent
graph unsafe w19 w19-L8 cinder 2 d3 before absent
