"""Read-only tracing of actual H9b stress stages, installed only in the probe."""
from unittest.mock import patch
from contextlib import contextmanager

import numpy as np


class StressTrace:
    def __init__(self, converter, stack, schedule_factory):
        self.converter = converter
        self.stack = stack
        self.schedule_factory = schedule_factory
        self.current = None

    def _record(self, label, fields):
        state = self.current
        if fields is not state["fields"]:
            raise ValueError("Unexpected stress field identity")
        v = state["verts"]
        posed = {p["pose_key"]: (v+self.stack(fields,p["weights"],v)).copy()
                 for p in state["schedule"]}
        state["stages"].append((label,posed))

    @contextmanager
    def installed(self):
        rounds = self.converter.run_stress_rounds
        limit = self.converter.limit_pose_stretch

        def trace_rounds(engine, sg, s_dict, edit_set, stress_poses, ver, seen):
            if self.current is None:
                self.current = dict(verts=sg.verts,fields=s_dict,rounds=0,stages=[],
                                    schedule=self.schedule_factory(stress_poses))
                self._record("pre_stress",s_dict)
            state = self.current
            if state["fields"] is not s_dict:
                raise ValueError("Prior stress trace was not consumed")
            state["rounds"] += 1
            run = state["rounds"]
            count = 0
            calibrate = engine.calibrate_stacked_stress_pose

            def trace_calibrate(*args, **kwargs):
                nonlocal count
                # Actual call, not a cache hit; original method owns mutations.
                result = calibrate(*args, **kwargs)
                count += 1
                self._record("rounds%d/calibration%02d/%s"%(run,count,args[6]),s_dict)
                return result

            with patch.object(engine,"calibrate_stacked_stress_pose",new=trace_calibrate):
                return rounds(engine,sg,s_dict,edit_set,stress_poses,ver,seen)

        def trace_limit(verts, topo, fields, editable, weights, *args, **kwargs):
            out = limit(verts,topo,fields,editable,weights,*args,**kwargs)
            state = self.current
            if state is not None and state["fields"] is fields:
                n = state.setdefault("limiter_calls",0)+1
                state["limiter_calls"] = n
                if out:
                    self._record("pose_stretch/%02d"%n,fields)
            return out

        with patch.object(self.converter,"run_stress_rounds",new=trace_rounds), \
             patch.object(self.converter,"limit_pose_stretch",new=trace_limit):
            yield

    def consume(self, sg, fields, legacy):
        """Pair by actual observer order and verify exact endpoint coordinates."""
        state = self.current
        self.current = None
        if state is None or not np.array_equal(state["verts"],sg.verts):
            raise ValueError("Missing or mismatched stress trace")
        for p in state["schedule"]:
            key,w = p["pose_key"],p["weights"]
            for record,deltas in ((state["stages"][0][1],fields),(state["stages"][-1][1],legacy)):
                if not np.array_equal(record[key],sg.verts+self.stack(deltas,w,sg.verts)):
                    raise ValueError("Stress trace endpoint mismatch: "+key)
        return state["stages"]


def trace_summary(sg, stages, schedule, rest, surfaces, scoring, metrics):
    """Track fixed final worst edge as well as the evolving worst center edge."""
    v = np.asarray(sg.verts,dtype=float)
    a,b = metrics.unique_edges(sg.tris)
    lens = np.linalg.norm(v[a]-v[b],axis=1)
    band = np.abs(v[:,0])<=4.5
    edges = np.flatnonzero((band[a]|band[b])&(lens>1e-6))
    oracle = metrics.build_rest_oracle(v,sg.tris,rest,
        eps_rest=float(scoring.get("eps_rest",metrics.DEFAULT_EPS_REST)))
    eps = float(scoring.get("eps",metrics.DEFAULT_VISIBILITY_EPS))
    out = dict(reason="stress_trace_only",vertices=len(v),stage_count=len(stages),
               trace={},trace_overview={})
    if not len(edges):
        return out
    def growth(pos):
        return np.linalg.norm(pos[a[edges]]-pos[b[edges]],axis=1)-lens[edges]
    for p in schedule:
        key = p["pose_key"]
        end = growth(stages[-1][1][key])
        j = int(np.argmax(end))
        worst = int(edges[j])
        rows = []
        for label,positions in stages:
            posed = positions[key]
            g = growth(posed)
            q = metrics.query_signed_distance(posed,surfaces[key],eps=eps)
            extra = np.maximum(0.,np.minimum(oracle["rest_signed"],0.)-q["signed_dist"])
            focus = band & q["confirmed"]
            rows.append(dict(stage=label,final_edge_growth=round(float(g[j]),4),
                max_edge_growth=round(float(g.max()),4),
                center_hits=int(focus.sum()),center_deeper_than_rest=int((focus&(extra>eps)).sum()),
                max_added_depth=round(float(extra[focus].max(initial=0.)),4)))
        changes = [dict(stage=y["stage"],edge_growth_change=round(y["final_edge_growth"]-x["final_edge_growth"],4),
                        center_hits_change=y["center_hits"]-x["center_hits"],
                        max_added_depth_change=round(y["max_added_depth"]-x["max_added_depth"],4))
                   for x,y in zip(rows,rows[1:])]
        out["trace"][key] = rows
        out["trace_overview"][key] = dict(final_edge=[int(a[worst]),int(b[worst])],
            rest_xyz=v[[a[worst],b[worst]]].round(3).tolist(),pre=rows[0],h9b=rows[-1],
            largest_growth_steps=sorted((x for x in changes if x["edge_growth_change"]>0),
                                         key=lambda x:-x["edge_growth_change"])[:3],
            largest_contraction_steps=sorted((x for x in changes if x["edge_growth_change"]<0),
                                             key=lambda x:x["edge_growth_change"])[:3])
    return out
