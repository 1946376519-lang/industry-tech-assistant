"""Build exact, bounded source selections with Python Unicode code-point offsets."""
import re


SENTENCE_END = re.compile(r'[。！？!?；;\n]+')


def build_source_units(snapshot):
    """Return globally ordered units without rewriting any paragraph characters."""
    units = []
    for section in ('claims', 'description'):
        for paragraph in snapshot[section]:
            text = paragraph['text']
            start = 0
            ends = [match.end() for match in SENTENCE_END.finditer(text)]
            if not ends or ends[-1] != len(text):
                ends.append(len(text))
            for end in ends:
                for offset in range(start, end, 500):
                    stop = min(offset + 500, end)
                    piece = text[offset:stop]
                    if piece.strip():
                        units.append(dict(unit_id=f'u{len(units) + 1:06d}', section=section,
                                          paragraph_id=paragraph['id'], start=offset, end=stop, text=piece))
                start = end
    return units
