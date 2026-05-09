"""
retriever.py — BM25 retrieval with EXPANDED medical synonyms.

CHANGES from previous version (v2):
- Major medical synonym table expansion targeting the vocab gaps that caused
  misses in v1 (AIHA, hemolytic mechanisms, blood products, IgA, etc.)
- Now tokenizes inside synonym-expanded text recursively so multi-word
  synonyms actually contribute terms to the index search.
- Synonym expansion is now applied during INDEXING too (not just queries),
  so cards that use one term match queries that use the synonym.
"""

import re
import pickle
import math
from collections import Counter
from pathlib import Path
from typing import List, Tuple
import numpy as np


def tokenize(text: str) -> List[str]:
    """Tokenize. Keep hyphenated medical terms together and as parts."""
    text = text.lower()
    text = re.sub(r'[^a-z0-9\-\s]', ' ', text)
    tokens = []
    for t in text.split():
        t = t.strip('-')
        if len(t) >= 2:
            tokens.append(t)
            if '-' in t:
                tokens.extend([p for p in t.split('-') if len(p) >= 2])
    return tokens


# MASSIVELY expanded synonym table - covers vocab gaps from v1 misses
MEDICAL_SYNONYMS = {
    # Cell types
    'rbc': ['rbcs', 'erythrocyte', 'erythrocytes', 'red blood cell', 'red cell', 'red cells'],
    'wbc': ['leukocyte', 'leukocytes', 'white blood cell', 'white cell'],
    'plt': ['platelet', 'platelets', 'thrombocyte'],

    # Immunoglobulin
    'igm': ['immunoglobulin m', 'immunoglobulin-m', 'pentameric antibody'],
    'igg': ['immunoglobulin g', 'immunoglobulin-g'],
    'iga': ['immunoglobulin a', 'immunoglobulin-a', 'secretory antibody'],
    'ige': ['immunoglobulin e', 'immunoglobulin-e', 'allergy antibody'],

    # Hemolytic disease / reactions (THE BIG VOCAB FIX)
    'hdfn': ['hemolytic disease newborn', 'hemolytic disease of the newborn',
             'erythroblastosis fetalis', 'rh hemolytic disease', 'abo hemolytic disease',
             'isoimmunization', 'alloimmunization newborn'],
    'aiha': ['autoimmune hemolytic anemia', 'autoimmune hemolysis',
             'warm aiha', 'cold aiha', 'warm agglutinin', 'cold agglutinin',
             'igg mediated hemolytic', 'igm mediated hemolytic', 'antibody mediated hemolysis'],
    'ahtr': ['acute hemolytic transfusion reaction', 'acute hemolytic reaction',
             'abo incompatibility reaction', 'intravascular hemolysis transfusion'],
    'dhtr': ['delayed hemolytic transfusion reaction', 'delayed hemolytic reaction',
             'extravascular hemolysis transfusion'],
    'fnhtr': ['febrile nonhemolytic transfusion reaction', 'febrile non hemolytic',
              'febrile transfusion reaction', 'cytokine reaction transfusion'],
    'trali': ['transfusion related acute lung injury', 'transfusion lung injury',
              'noncardiogenic pulmonary edema transfusion', 'donor antibody lung'],
    'taco': ['transfusion associated circulatory overload', 'transfusion volume overload',
             'cardiogenic pulmonary edema transfusion'],
    'ta-gvhd': ['transfusion associated graft versus host', 'transfusion gvhd',
                't lymphocyte engraftment'],

    # Hemolysis mechanisms (KEY VOCAB FIX)
    'extravascular hemolysis': ['splenic macrophage', 'spleen rbc destruction',
                                 'spherocyte formation', 'igg coated rbc', 'reticuloendothelial',
                                 'opsonized rbc', 'macrophage phagocytosis'],
    'intravascular hemolysis': ['mac complement lysis', 'membrane attack complex',
                                 'igm complement', 'hemoglobinuria',
                                 'free hemoglobin', 'haptoglobin decrease'],
    'extravascular': ['spleen', 'splenic', 'macrophage'],
    'intravascular': ['vascular', 'mac', 'complement'],
    'hemolysis': ['hemolytic', 'rbc destruction', 'rbc lysis', 'red cell breakdown',
                  'erythrocyte destruction'],
    'spherocyte': ['spherocytosis', 'spherical rbc'],

    # Blood products
    'ffp': ['fresh frozen plasma', 'plasma transfusion', 'plasma product'],
    'pcc': ['prothrombin complex concentrate', 'four factor concentrate', 'kcentra'],
    'prbc': ['packed red blood cells', 'packed rbcs', 'packed cells', 'red cell transfusion'],
    'cryo': ['cryoprecipitate', 'cryo precipitate', 'fibrinogen concentrate'],
    'platelet transfusion': ['platelet product', 'platelet unit', 'apheresis platelets',
                             'increase platelet count', 'raise platelet'],
    'rhig': ['rh immune globulin', 'rhogam', 'anti-d immunoglobulin', 'anti d ig'],
    'ddavp': ['desmopressin', 'vasopressin analog', 'release vwf'],
    'ivig': ['intravenous immunoglobulin', 'iv immune globulin', 'pooled immunoglobulin',
             'transient platelet rise', 'itp treatment'],

    # Drug reversal (VOCAB FIX)
    'warfarin reversal': ['vitamin k', 'pcc', 'ffp warfarin', 'reverse warfarin',
                          'rapid warfarin reversal', 'inr correction'],
    'heparin reversal': ['protamine', 'protamine sulfate'],
    'thrombolytic reversal': ['platelet transfusion bleeding', 'cryoprecipitate bleeding',
                              'pcc reversal', 'ffp reversal'],

    # Coagulation tests
    'dat': ['direct antiglobulin test', 'direct coombs', 'coombs test',
            'in vivo sensitization', 'antibody coated rbc'],
    'iat': ['indirect antiglobulin test', 'indirect coombs', 'antibody screen',
            'crossmatch test'],

    # Hypersensitivity
    'type i hsr': ['type 1 hypersensitivity', 'ige mediated', 'anaphylaxis',
                   'mast cell degranulation', 'allergic reaction'],
    'type ii hsr': ['type 2 hypersensitivity', 'cytotoxic hypersensitivity',
                    'antibody dependent cellular destruction', 'cellular destruction',
                    'igg igm complement mediated'],
    'type iii hsr': ['type 3 hypersensitivity', 'immune complex'],
    'type iv hsr': ['type 4 hypersensitivity', 'delayed type hypersensitivity', 't cell mediated'],
    'anaphylaxis': ['anaphylactic', 'iga deficiency reaction', 'iga anaphylaxis',
                    'hypotension wheezing transfusion', 'urticaria angioedema'],

    # Blood typing
    'abo': ['abo blood group', 'abo system', 'blood typing'],
    'rh system': ['rh blood group', 'rhesus', 'd antigen'],
    'universal donor': ['type o blood', 'o negative', 'o-'],
    'universal recipient': ['type ab blood', 'ab positive', 'ab+'],
    'bombay': ['bombay phenotype', 'h antigen deficient', 'no h antigen'],
    'forward typing': ['forward grouping', 'patient rbc antigens'],
    'reverse typing': ['reverse grouping', 'patient serum antibodies'],

    # Other transfusion concepts
    'citrate toxicity': ['hypocalcemia transfusion', 'citrate chelator',
                         'paresthesia transfusion', 'massive transfusion calcium'],
    'hyperkalemia transfusion': ['old blood unit potassium', 'rbc lysis storage',
                                  'stored blood potassium'],
    'leukoreduction': ['leukocyte reduction', 'wbc filter', 'filter blood',
                       'cytomegalovirus reduction'],
    'irradiation': ['gamma irradiation', 'irradiated blood', 'inactivate t lymphocytes'],
    'massive transfusion': ['mtp', 'massive transfusion protocol', '1:1:1 ratio',
                            'trauma transfusion'],

    # Newborn / pregnancy
    'newborn': ['neonate', 'neonatal', 'infant', 'baby'],
    'first pregnancy': ['first exposure', 'primary exposure', 'previously unexposed'],
    'first exposure': ['primary response', 'igm response', 'naive antibody'],

    # AIHA disease associations (VOCAB FIX)
    'warm aiha': ['warm autoimmune hemolytic anemia', 'igg aiha', 'idiopathic warm',
                  'sle hemolysis', 'lupus hemolysis', 'cll hemolysis', 'methyldopa hemolysis',
                  'drug induced hemolytic'],
    'cold aiha': ['cold autoimmune hemolytic anemia', 'igm aiha', 'cold agglutinin disease',
                  'mycoplasma cold agglutinin', 'ebv cold agglutinin'],
}


def expand_query_tokens(tokens: List[str]) -> List[str]:
    """Add medical synonym tokens to query."""
    out = list(tokens)
    text = ' '.join(tokens)
    for key, synonyms in MEDICAL_SYNONYMS.items():
        if key in text:
            for s in synonyms:
                out.extend(tokenize(s))
        for s in synonyms:
            if s in text:
                out.extend(tokenize(key))
                # Also add other synonyms in the same group
                for other_s in synonyms:
                    if other_s != s:
                        out.extend(tokenize(other_s))
    return out


def expand_doc_tokens(tokens: List[str]) -> List[str]:
    """Same expansion applied to documents at index time. This is the
    KEY change — now if a card mentions 'cold agglutinin disease',
    the index ALSO contains 'igm aiha' tokens, so a query for IgM AIHA finds it."""
    return expand_query_tokens(tokens)


# ── BM25 index ────────────────────────────────────────────────────────────────

class BM25Retriever:
    """In-memory BM25 with medical synonym expansion on BOTH index and query."""

    def __init__(self, k1: float = 1.5, b: float = 0.75, expand_index: bool = True):
        self.k1 = k1
        self.b = b
        self.expand_index = expand_index
        self.docs_tokens: List[List[str]] = []
        self.doc_lengths: np.ndarray = None
        self.avgdl: float = 0
        self.df: dict = {}
        self.idf: dict = {}
        self.term_to_docs: dict = {}

    def fit(self, documents: List[str]):
        print(f"[bm25] Tokenizing {len(documents):,} documents (with synonym expansion)...")
        if self.expand_index:
            self.docs_tokens = [expand_doc_tokens(tokenize(d)) for d in documents]
        else:
            self.docs_tokens = [tokenize(d) for d in documents]

        self.doc_lengths = np.array([len(d) for d in self.docs_tokens], dtype=np.float32)
        self.avgdl = float(self.doc_lengths.mean()) if len(self.doc_lengths) else 1.0

        print(f"[bm25] Building inverted index...")
        self.term_to_docs = {}
        self.df = {}
        for doc_idx, tokens in enumerate(self.docs_tokens):
            tf_counter = Counter(tokens)
            for term, tf in tf_counter.items():
                self.df[term] = self.df.get(term, 0) + 1
                self.term_to_docs.setdefault(term, []).append((doc_idx, tf))

        N = len(self.docs_tokens)
        self.idf = {}
        for term, df in self.df.items():
            self.idf[term] = math.log(1 + (N - df + 0.5) / (df + 0.5))

        print(f"[bm25] Indexed {len(self.idf):,} unique terms across {N:,} docs "
              f"(avg doc length {self.avgdl:.0f} tokens)")

    def search(self, query: str, top_k: int = 50, expand: bool = True):
        query_tokens = tokenize(query)
        if expand:
            query_tokens = expand_query_tokens(query_tokens)

        scores = {}
        for term in set(query_tokens):
            if term not in self.idf:
                continue
            idf = self.idf[term]
            for doc_idx, tf in self.term_to_docs[term]:
                doc_len = self.doc_lengths[doc_idx]
                num = tf * (self.k1 + 1)
                den = tf + self.k1 * (1 - self.b + self.b * doc_len / self.avgdl)
                scores[doc_idx] = scores.get(doc_idx, 0.0) + idf * num / den

        if not scores:
            return []

        items = sorted(scores.items(), key=lambda x: -x[1])[:top_k]
        return items

    def save(self, path: str):
        with open(path, 'wb') as f:
            pickle.dump({
                'k1': self.k1, 'b': self.b,
                'doc_lengths': self.doc_lengths,
                'avgdl': self.avgdl,
                'df': self.df, 'idf': self.idf,
                'term_to_docs': self.term_to_docs,
                'n_docs': len(self.docs_tokens),
                'expand_index': self.expand_index,
            }, f)

    @classmethod
    def load(cls, path: str):
        with open(path, 'rb') as f:
            data = pickle.load(f)
        r = cls(k1=data['k1'], b=data['b'],
                expand_index=data.get('expand_index', True))
        r.doc_lengths = data['doc_lengths']
        r.avgdl = data['avgdl']
        r.df = data['df']
        r.idf = data['idf']
        r.term_to_docs = data['term_to_docs']
        r.docs_tokens = [None] * data['n_docs']
        return r


def build_or_load_index(cards, index_path: str = "anking_index.pkl",
                        force_rebuild: bool = False):
    if not force_rebuild and Path(index_path).exists():
        print(f"[index] Loading cached index from {index_path}")
        try:
            with open(index_path, 'rb') as f:
                data = pickle.load(f)
            if data.get('n_docs') == len(cards):
                retriever = BM25Retriever.load(index_path + '.bm25')
                return cards, retriever
        except Exception as e:
            print(f"[index] Cache invalid ({e}), rebuilding")

    print(f"[index] Building expanded BM25 index over {len(cards):,} cards")
    retriever = BM25Retriever()
    retriever.fit([c.searchable_text for c in cards])

    with open(index_path, 'wb') as f:
        pickle.dump({'cards': cards, 'n_docs': len(cards)}, f)
    retriever.save(index_path + '.bm25')

    print(f"[index] Saved to {index_path}")
    return cards, retriever


def load_full_index(index_path: str = "anking_index.pkl"):
    with open(index_path, 'rb') as f:
        data = pickle.load(f)
    retriever = BM25Retriever.load(index_path + '.bm25')
    return data['cards'], retriever
