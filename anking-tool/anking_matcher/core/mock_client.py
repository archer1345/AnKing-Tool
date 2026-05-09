"""
mock_client.py — A fake Anthropic client for testing the pipeline without an API key.

Mimics the response shape of anthropic.Anthropic().messages.create().
Used by tests/dry-run mode only.
"""

import json
import re


class MockResponse:
    def __init__(self, text):
        self.content = [type('obj', (), {'text': text})()]


class MockClient:
    """Simulates Claude responses by inspecting the prompt and returning
    plausible structured output. Good for verifying pipeline integrity."""

    class _Messages:
        def __init__(self, parent):
            self.parent = parent

        def create(self, model, max_tokens, messages):
            prompt = messages[0]["content"]

            # Concept extraction prompt
            if "Extract every atomic, testable fact" in prompt:
                return MockResponse(self._mock_extraction(prompt))

            # Judge prompt
            if "validating whether AnKing flashcards match" in prompt:
                return MockResponse(self._mock_judge(prompt))

            # Gap-fill prompt
            if "creating Anki flashcards" in prompt:
                return MockResponse(self._mock_gap_fill(prompt))

            return MockResponse('{"facts": []}')

        def _mock_extraction(self, prompt):
            # Pull a simple set of facts based on the lecture title detection
            facts = [
                {"fact": "ABO antibodies are naturally occurring IgM that activate complement.",
                 "concept": "ABO antibody class", "objective": 1, "priority": "high",
                 "queries": ["ABO IgM", "natural ABO antibodies", "complement activation ABO"]},
                {"fact": "The most immunogenic Rh antigen is D.",
                 "concept": "Rh antigen immunogenicity", "objective": 1, "priority": "high",
                 "queries": ["Rh D immunogenic", "most immunogenic Rh", "D antigen"]},
                {"fact": "Bombay phenotype patients lack the H antigen.",
                 "concept": "Bombay phenotype", "objective": 1, "priority": "medium",
                 "queries": ["Bombay phenotype H antigen", "lacks H substance"]},
                {"fact": "Cryoprecipitate contains Factor VIII, fibrinogen, and vWF.",
                 "concept": "Cryoprecipitate composition", "objective": 2, "priority": "high",
                 "queries": ["cryoprecipitate factor VIII fibrinogen", "cryo composition"]},
                {"fact": "TRALI is non-cardiogenic pulmonary edema from anti-neutrophil antibodies.",
                 "concept": "TRALI mechanism", "objective": 5, "priority": "high",
                 "queries": ["TRALI mechanism", "transfusion related acute lung injury", "anti-neutrophil antibodies"]},
                {"fact": "AHTR is most commonly caused by ABO incompatibility.",
                 "concept": "AHTR etiology", "objective": 5, "priority": "high",
                 "queries": ["AHTR ABO incompatibility", "acute hemolytic transfusion ABO"]},
                {"fact": "Citrate in stored blood causes hypocalcemia by chelating calcium.",
                 "concept": "Citrate toxicity", "objective": 2, "priority": "medium",
                 "queries": ["citrate hypocalcemia transfusion", "citrate chelator calcium"]},
                {"fact": "RhIG (RhoGAM) is given to Rh-negative mothers within 72 hours of delivery.",
                 "concept": "RhIG indications", "objective": 1, "priority": "high",
                 "queries": ["RhoGAM 72 hours", "RhIG Rh-negative mother", "anti-D immunoglobulin"]},
            ]
            return json.dumps({"facts": facts})

        def _mock_judge(self, prompt):
            # Count [n] markers to know how many candidates
            n = len(re.findall(r'\n\[\d+\]', prompt))
            # Mostly say partial, some yes, some no
            verdicts = []
            for i in range(n):
                if i < 2:
                    verdicts.append("yes")
                elif i < 5:
                    verdicts.append("partial")
                else:
                    verdicts.append("no")
            return json.dumps(verdicts)

        def _mock_gap_fill(self, prompt):
            # Return a couple of mock cards
            return json.dumps([
                {"text": "Mock fact: {{c1::placeholder}} answer.",
                 "extra": "This is a mock card.",
                 "category": "Mock"}
            ])

    def __init__(self):
        self.messages = MockClient._Messages(self)
