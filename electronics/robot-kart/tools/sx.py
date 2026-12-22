import re
TOK=re.compile(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+')
def parse(t):
    st=[[]]
    for m in TOK.finditer(t):
        k=m.group()
        if k=='(': st.append([])
        elif k==')':
            x=st.pop(); st[-1].append(x)
        else: st[-1].append(k)
    return st[0][0]
def dump(x,d=0):
    if isinstance(x,str): return x
    if all(isinstance(i,str) for i in x): return '('+' '.join(x)+')'
    s='('; first=True
    for i in x:
        if isinstance(i,str): s+=('' if first else ' ')+i
        else: s+='\n'+'\t'*(d+1)+dump(i,d+1)
        first=False
    return s+'\n'+'\t'*d+')'
def kids(x,n): return [i for i in x if isinstance(i,list) and i[0]==n]
def kid(x,n):
    k=kids(x,n); return k[0] if k else None
