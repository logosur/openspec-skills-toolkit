"""R10: what a stop writes is not activity. From the order to stop a session, and until the model answers in it again
(an error of the service is no answer), whether it is cold is read from the last answer the model gave before that
order, which is what kept its cache alive. It can only find more sessions stopped, never fewer."""
from .. import transcripts
from . import record


def counted(ids, paths):
    """None when the time of the transcript counts, as for any session. Otherwise a 1-tuple with the epoch that counts
    instead of it, None inside when no answer is known: such a session is cold. A file of attempts that cannot be read
    lets the time of the transcript count for nobody."""
    data = record.load()
    since = None
    if data is not None:
        ordered = [one['ordered_at'] for one in data['attempts'].values()
                   if one.get('session') in ids and one.get('ordered_at')]
        if not ordered:
            return None
        since = max(ordered)
    answers = [one['_ts'] for path in paths for one in transcripts.conv_records(path)
               if one['type'] == 'assistant' and not one.get('isApiErrorMessage')]
    if since is not None:
        if any(at > since for at in answers):
            return None
        answers = [at for at in answers if at <= since]
    return (max(answers, default=None),)
