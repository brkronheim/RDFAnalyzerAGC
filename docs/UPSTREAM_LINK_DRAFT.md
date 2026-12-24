# Link contribution draft

**Title** — Add RDFAnalyzerCore Analysis Grand Challenge implementation

Please consider adding the RDFAnalyzerCore implementation to the AGC
implementations list. It is a standalone project with native C++ and
Python/Numba implementations of the CMS task-2 histogram and integrated
jet-assignment workflows, plus a direct-TTree port of the companion ATLAS
four-lepton example.

The public-data quickstart uses Core v1.1.0 and the AGC v2.0.0 release.
The small CMS comparison checks nominal and systematic bins, flows and
statistical variances against the pinned IRIS-HEP processor. The project also
documents fresh nine-sample and full-inventory XRootD template production
and fits with the Core development candidate. The full report retains the
archived-template bin residuals, BDT score-tie examples and the published
ROOT resolution comparison. The timing records identify each workload,
backend and resource configuration.

**Proposed README entry**

> RDFAnalyzerCore implementation with native C++ and Python/Numba, CMS task-2
> histogram and integrated ML checkpoints, and the companion ATLAS HZZ workflow.

Use the reviewed public repository URL for that entry. The README links to
the dependency pins, execution instructions, validation evidence and raw
timing trials. The same entry can link to this project from the Core README.
