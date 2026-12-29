"""Position-aligned digit features for a greedy trajectory. No coordinate marginals."""
import re


def align(raw, ids, tokenizer):
    # Skip framing specials using the same public decode policy as the locator.
    m = re.fullmatch(r"\s*\[\s*(0|[1-9][0-9]{0,3})\s*,\s*(0|[1-9][0-9]{0,3})\s*\]\s*",raw)
    if not m or max(map(int,m.groups())) > 1000:
        return None
    pieces = [tokenizer.decode([i],skip_special_tokens=True,clean_up_tokenization_spaces=False)
              for i in ids]
    if "".join(pieces) != raw:
        return None
    offset, result = 0, []
    for step, word in enumerate(pieces):
        if re.search("[0-9]",word):
            if not re.fullmatch("[0-9]",word):
                return None
            axis = "x" if offset < m.end(1) else "y"
            result.append((step,axis,int(word)))
        offset += len(word)
    return result if len(result)==sum(map(len,m.groups())) else None


def digit_ids(tokenizer):
    tokens=[tokenizer.encode(str(n),add_special_tokens=False) for n in range(10)]
    if not all(len(a)==1 for a in tokens) or len({a[0] for a in tokens})!=10:
        raise ValueError("Expected 10 distinct single digit tokens")
    return [a[0] for a in tokens]


def features(raw, ids, scores, tokenizer, digits):
    import torch
    slots=align(raw,ids,tokenizer)
    if not slots or len(scores)!=len(ids):
        return None
    if any(ids[i]!=digits[d] for i,_,d in slots):
        return None
    # Compute statistics only over digit positions, never serialize full vocab logits.
    rows=torch.stack([scores[i][0] for i,_,_ in slots]).float()
    prob=rows.softmax(dim=-1)
    numeric=prob[:,digits]
    mass=numeric.sum(dim=-1)
    conditional=numeric/mass.clamp_min(1e-30)[:,None]
    idx=torch.tensor([d for _,_,d in slots],device=rows.device).view(-1,1)
    chosen=numeric.gather(1,idx).flatten()
    def entropy(p):
        return -torch.special.xlogy(p,p).sum(dim=-1)
    best=prob.topk(2,dim=-1).values
    vals=torch.stack([chosen,mass,entropy(prob),entropy(conditional),best[:,0]-best[:,1]],dim=1)
    if not torch.isfinite(vals).all().item() or (chosen<=0).any().item():
        return None
    vals=vals.tolist()
    return {"p_min":min(v[0] for v in vals),"entropy_mean":sum(v[2] for v in vals)/len(vals),
            "digit_entropy_mean":sum(v[3] for v in vals)/len(vals),"margin_min":min(v[4] for v in vals),
            "steps":[dict(step=i,axis=a,digit=d,p=v[0],digit_mass=v[1],entropy=v[2],
                          digit_entropy=v[3],margin=v[4]) for (i,a,d),v in zip(slots,vals)]}
