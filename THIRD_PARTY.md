# Third-party software

The [Apache 2.0 license](LICENSE) and [NOTICE](NOTICE) cover KaasLens. The source ZIP contains project files and a [lockfile](uv.lock) with dependency versions and hashes. Users install [uv](https://docs.astral.sh/uv/) separately. It prepares Python and the project dependencies locally. Those components retain their own terms.

## Offline reports

KaasLens embeds Plotly.js from the installed Plotly package in generated HTML so charts work offline. Plotly 6.5.2 includes [Plotly.js 3.3.1](https://github.com/plotly/plotly.js/tree/v3.3.1). Keep inline credits and the [chart notices](third_party/COMMON-NOTICES.txt) for Plotly.js and [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js/blob/v4.7.1/LICENSE.txt) when redistributing those reports. Recheck the embedded code and upstream notices when changing Plotly.

## Release scope

Distribute the reviewed source tree only. Exclude virtual environments, dependency wheels, Python binaries, native runtimes and generated reports. Desktop distribution is deferred. Any future bundled release needs its own inventory and redistribution review, including the outstanding Visual C++ runtime review.
