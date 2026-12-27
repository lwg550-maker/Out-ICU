# Out-ICU | 11-input analysis (11input-v1)

**Predicting mortality after intensive care discharge in adults with acute traumatic brain injury: from the ICU course to an 11-input model**
Wengang Li, Zhiling Tan, Youzhong Ye, Jun Lyu and Xiangyu Wang.

This is the code-and-definitions release for the 11-input manuscript. Its starting point is the end of the first eligible continuous ICU episode for an adult with acute traumatic brain injury who survived the episode. The outcomes are 90- and 180-day all-cause mortality, including subsequent deaths during the same admission.

## Start here

1. [Predictors and time rules](definitions/VARIABLE_RULES.md): nested clinical models, expanded electronic records and manual inputs.
2. [Workflow, environment and restricted inputs](docs/REPRODUCTION.md): which source entry points produce which analyses. The current adapters are in [code/Renew](code/Renew/), **not** the stand-alone legacy programs in the base code.
3. [Selected inputs](definitions/SELECTED_INPUTS.json) and [ordered columns of the locked 11-input design](definitions/LOCKED_11_DESIGN_ORDER.json). These are specifications, not fitted parameters.
4. [Calculator source](code/Renew/calculator11/): input form template and native scoring function. No trained object is embedded in these files.

## Offline checks

Run from this release directory, without study data or any connection to a database. Use Python 3.12 with the [scientific dependencies](requirements.txt) for the two scientific tests, and Node.js for the optional UI/scoring test.

~~~sh
python -B verify_public.py
python -B test_scientific_rules.py
python -B test_wiring.py
node test_calculator.js
~~~

These verify file integrity, executable preprocessing and selection rules on artificial examples, imports and input contracts. They do not reproduce clinical estimates or fit models. Numerical results are reported in the article and its supplement. The [earlier 10-input archive](../2026-11-08/README.md) is preserved for provenance and is not a source of results for this version.

## Access and rights

Source: Johnson et al. MIMIC-IV (version 3.1). PhysioNet, 2024. [doi:10.13026/kpb9-mt58](https://doi.org/10.13026/kpb9-mt58). Access requires credentialing, training and agreement to the [PhysioNet terms](https://physionet.org/content/mimiciv/3.1/). The applicable data-use terms also govern derivatives. The public repository does not supply the study's patient-level inputs, row identifiers, fold assignments, individual predictions, SHAP backgrounds or point data, model objects, fitted preprocessing parameters, baseline hazards or local authorizations. Exact study replay requires the corresponding controlled inputs and environment, not just a database login.

The [repository license](../../LICENSE) covers the authors' software, not third-party data or trained models. The adapted Newton solver in `code/src/project_b/shared_core_solver_v3.py` derives from lifelines 0.30.0; see its [MIT notice](THIRD_PARTY/lifelines-LICENSE.txt).
