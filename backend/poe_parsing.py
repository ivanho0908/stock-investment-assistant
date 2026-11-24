"""Unwrap exactly one JSON Markdown block without editing its contents."""
import json
import re


def prepare_json(raw,schema=None):
    candidate=raw
    fenced=re.fullmatch(r'\s*```json[ \t]*\r?\n([\s\S]*?)\r?\n```\s*',raw,re.IGNORECASE)
    unwrapped=bool(fenced and '```' not in fenced.group(1))
    if unwrapped:candidate=fenced.group(1)
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('Duplicate JSON key')
            result[key]=value
        return result
    def finite(value):raise ValueError('Non-finite JSON number')
    parsed=False;valid=False if schema else None
    try:
        data=json.loads(candidate,object_pairs_hook=unique,parse_constant=finite)
        parsed=True
        if schema:schema.model_validate(data);valid=True
    except ValueError:pass
    return candidate,{'raw_format_compliant':parsed and not unwrapped,
                      'parsed_after_unwrap':parsed and unwrapped,'json_parsed':parsed,
                      'schema_valid':valid,'raw_format_violation':unwrapped or not parsed,
                      'format_issues':[] if parsed and not unwrapped else ['Raw Format Violation'],
                      'parsing_policy':'poe-json-fence-v2; no content repair'}
