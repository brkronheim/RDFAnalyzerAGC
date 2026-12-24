#!/usr/bin/env python3
"""Plot the measured local workload stages and the controlled RTT observations."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def read(directory, name):
    return json.loads((directory/f"{name}.json").read_text())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    stage_source=read(args.evidence,"local-stage")
    stages=("reco-nominal","reco-weights","reco-shapes","reco-all","features-all","score-all","integrated-all")
    names=("Nominal","Weight variations","Kinematic variations","Complete reco","Build features","Score all rows","Score and fill")
    columns=("Core C++","Direct RDF")
    figure,axes=plt.subplots(1,2,figsize=(11.4,5.7),layout="constrained")
    ax=axes[0]
    y=np.arange(len(stages))
    for backend,label,delta,color in zip(("core","bare"),columns,(-.14,.14),("#17686c","#aa6828"),strict=True):
        values=np.array([[t["worker_cpu_s"] for t in stage_source["trials"]
                          if t["recipe"]["name"]==backend+"-"+stage] for stage in stages])
        ax.barh(y+delta,np.median(values,axis=1),height=.24,label=label,color=color,alpha=.8)
        for yi,obs in zip(y+delta,values,strict=True):
            ax.scatter(obs,np.full(len(obs),yi),s=9,color="black",zorder=4)
    ax.set_yticks(y,names)
    ax.invert_yaxis()
    ax.set_xlabel("Child CPU seconds")
    ax.set_title("Local reconstruction and inference",loc="left")
    ax.grid(axis="x",alpha=.25)
    ax.legend(frameon=False,loc="upper right")

    ax=axes[1]
    rtts=(.023,26.040,80.046)
    scenarios=[read(args.evidence,f"netem-{delay}") for delay in (0,13,40)]
    for recipe,label,color in (("root-prefetch","ROOT basket prefetch","#2a5b84"),
                               ("xrd-prefetch","Adaptor + basket prefetch","#9b643b"),
                               ("xrd-prefetch-lookahead","Adaptor + basket prefetch + lookahead","#18820b")):
        observations=[[t["elapsed_s"] for t in r["trials"] if t["recipe"]["name"]==recipe] for r in scenarios]
        ax.plot(rtts,[np.median(row) for row in observations],marker="o",label=label,color=color)
        for rtt,row in zip(rtts,observations,strict=True):
            ax.scatter([rtt]*len(row),row,color=color,s=14,alpha=.6)
    ax.set_xlabel("Measured loopback RTT (ms)")
    ax.set_ylabel("Elapsed seconds including merge and validation")
    ax.set_title("Isolated XRootD latency diagnostic",loc="left")
    ax.grid(alpha=.25)
    ax.legend(frameon=False,loc="upper left",fontsize=8)
    figure.savefig(args.output,dpi=150)


if __name__=="__main__":
    main()
