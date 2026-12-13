"""Reproduce Fig. 1 and the data maps of the example (historical zero-based case 122)."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from grid_study import BASE, check_inputs, kernel, np, reduced_prediction, WeakResponses
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

def generate(dest):
    dest.mkdir(exist_ok=True,parents=True)
    n=48
    index=122
    inputs=check_inputs()
    g=kernel.Geometry(n)
    h=inputs["original"][index]
    field=kernel.full_solve(g,h)[0]
    prediction,coeff=reduced_prediction(kernel.Reduced(g,inputs["V48"]),h)
    estimates,_=WeakResponses(g,inputs["V48"]).evaluate(h,prediction,coeff)
    error=np.abs(field-prediction)
    arrays=[x.reshape(n,n) for x in (prediction,field,error)]
    info={"n":n,"index_zero_based":index,"h":h.tolist(),"full_peak":float(field.max()),
          "predicted_peak":float(prediction.max()),"peak_gap":abs(float(prediction.max()-field.max())),
          "error_linf":float(error.max()),"critical_cell_xy_one_based":[int(error.argmax()%n+1),int(error.argmax()//n+1)],
          "exceeding_cells":int((error>.001).sum()),**estimates}
    if not np.isclose(info["error_linf"],0.002211473035250655,atol=1e-11,rtol=0):
        raise ArithmeticError("Example no longer matches its source")
    (dest/"example.json").write_text(json.dumps(info,indent=2)+"\n",encoding="utf8")
    np.savez_compressed(dest/"figure_data.npz",prediction=arrays[0],reference=arrays[1],absolute_error=arrays[2])
    print(json.dumps(info))
    temperature=LinearSegmentedColormap.from_list("plate",["#143258","#245c89","#54a4b9","#c4e1cf","#fbe6a5","#ec894b","#ad2927"])
    errors=LinearSegmentedColormap.from_list("error",["#fff8ec","#f9d496","#ed8c4f","#c63e2b","#780620"])
    lo = np.floor(min(field.min(),prediction.min())*1000)/1000
    hi = np.ceil(max(field.max(),prediction.max())*1000)/1000
    for i,values in enumerate(arrays):
        a,b = (lo,hi) if i<2 else (0.,.00222)
        fig=plt.figure(figsize=(3.45,3.93))
        ax=fig.add_axes([.052,.198,.896,.78656])
        im=ax.imshow(values,origin="lower",interpolation="nearest",cmap=temperature if i<2 else errors,
                     vmin=a,vmax=b,extent=(0,1,0,1))
        if i==2:
            axis=(np.arange(n)+.5)/n
            ax.contour(axis,axis,values,levels=[.001],colors="#4E141C",linewidths=1.75)
        ax.set_xticks([]);ax.set_yticks([])
        for line in ax.spines.values():
            line.set_linewidth(.65)
            line.set_color("#494949")
        cb=fig.add_axes([.105,.122,.79,.033])
        ticks=[a,(a+b)/2,b] if i<2 else [0,.001,.002]
        labels=[f"{t:.3f}" for t in ticks] if i<2 else ["0","0.001","0.002"]
        bar=fig.colorbar(im,cax=cb,ticks=ticks,orientation="horizontal")
        bar.set_ticklabels(labels)
        cb.tick_params(axis="x",labelsize=15,length=2.5,pad=4)
        bar.outline.set_linewidth(.5)
        fig.savefig(dest/f"map{i}.png",dpi=220,facecolor="white")
        plt.close(fig)
    fig=plt.figure(figsize=(7.22,2.62))
    for i,values in enumerate(arrays):
        left=.026+.335*i
        ax=fig.add_axes([left,.145,.28,.77])
        ax.imshow(values,origin="lower",cmap="Greys",vmin=lo if i<2 else 0,vmax=hi if i<2 else .00222,
                  interpolation="nearest",extent=(0,1,0,1))
        if i==2:
            axis=(np.arange(n)+.5)/n
            ax.contour(axis,axis,values,levels=[.001],colors="black",linewidths=.8)
        ax.set_xticks([]);ax.set_yticks([])
        ax.set_title([r"(a)  $\widehat T$",r"(b)  $T$",r"(c)  $|T-\widehat T|$"][i],fontsize=11,pad=5)
        ax.set_xlabel(["max = 0.13182","max = 0.13197","max = 0.00221"][i],fontsize=10,labelpad=5)
        for spine in ax.spines.values():spine.set_linewidth(.6)
    fig.savefig(dest/"plate.pdf",bbox_inches="tight",pad_inches=.02)
    plt.close(fig)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    generate(parser.parse_args().folder)
