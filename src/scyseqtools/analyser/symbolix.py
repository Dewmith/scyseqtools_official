"""
Module used to serve the symbolic routines in the context of behavioral studies
"""
import csv
import io
# import json
import sys
import typing
import itertools

import numpy as np

# sys.path.append('/home/zarpe/scikits-symbolic/symbolic')
from scyseq import sequence as S
from scyseq import information as I
from scyseq import algorithmic as A
from scyseq import stochastic as T
from scyseq import operations as O

from scyseqtools.analyser.charts import FrequencyBars
from scyseqtools.analyser.reports import AnalysisResult, Detail
from scyseqtools.analyser.exports import SequenceExport, SequenceExports, TableExport
from scyseqtools.analyser.output_files import analysis_filename
from scyseqtools.analyser.recordings import recording_identity

SEQ_EXT = '.cdx'
SEP = ';'

# class PORTABLE_STRING(object):
#    pass



#class Sequence(LadonType):
#class Sequence():
#    pass
#    """
#    A usable representation of a symbolic sequence
#    """
#    alphabet = {'type': [PORTABLE_STRING],
#                'doc': 'List of coding items'}
#    svalues = {'type': [int],
#               'doc': 'The sequence itself, ie a list of integers'}

Data = list[dict[str, typing.Any]]

#class Data(LadonType):
#class Data(object):
#    pass
#    """
#    Information about data surrounding the symbolic sequence.
#    """
#    filename = {'type': PORTABLE_STRING,
#                'doc': 'Filename where data come from'}
#    sitename = {'type': PORTABLE_STRING,
#                'doc': 'Name of the recording site'}
#    codename = {'type': PORTABLE_STRING,
#                'doc': 'Name of the encoding framework'}
#    sequence = {'type': Sequence,
#                'doc': 'The sequence and its alphabet'}

#def get_symbolic(sequence):
#    """
#    Get the symbolic sequence from a data.sequence
#    """
#    return S.Sequence(sequence.svalues, sequence.alphabet)

#def sequence_to_file(filename, sitename, codename, sequence):
#    """
#    Gathers all information to pack in a file for a symbolic sequence
#    """
#    retfile = File()
#    retfile.name = filename
#    strio = io.StringIO()
#    res_dict = {'data': {\
#                sitename: {\
#                codename: {\
#                'seq': [int(sval) for sval in sequence.svalues],
#                'dico': dict((str(nos), sym)
#                        for nos, sym in enumerate(sequence.alphabet))}}}}
#
#    json.dump(res_dict, strio)
#    strio.seek(0) # otherwise strio.read returns an empty string
#    retfile.data = attachment(strio)
#    return retfile
#
#def table_to_file(filename, headers, table_rows):
#    """
#    Gathers all the information to pack in a file for a table of results
#    """
##    retfile = File()
##    retfile.name = filename
#    strio = io.StringIO()
#    strio.write(SEP.join(headers) + '\n')
#    for row in table_rows:
#        strio.write(SEP.join([str(item) for item in row]) + '\n')
#    strio.seek(0) # otherwise strio.read returns an empty string
##    retfile.data = attachment(strio)
#    retfile = strio.getvalue()
#    return retfile

def to_table(headers, rows):
    """
    Convert headers and rows to a list of lines ready to write to a file
    """
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer, delimiter=SEP, lineterminator='\n')
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue().splitlines(keepends=True)

def symbol_label(symbol):
    """
    Return the string label used by supported scyseq Symbol versions.
    """
    return getattr(symbol, 'strval', getattr(symbol, 'sval', str(symbol)))


def influence_probability_matrix(source, target, lag):
    """Estimate P(target[t + lag] | source[t]) with source states as rows."""
    return np.asarray(T.influence_matrix(target, source, lag, smooth=None))


def _recording(record):
    return record.get("identity") or recording_identity(record["filename"])


def _track(record):
    return record["sitename"], record["codename"]


def _track_key(record):
    return _recording(record).key, _track(record)


def _table_filename(parts, records, *, paired_records=None, parameters=()):
    inputs = map(_track_key, records)
    if paired_records is not None:
        inputs = zip(inputs, map(_track_key, paired_records))
    return analysis_filename(parts, (sorted(inputs), parameters))


def statistics_result(records):
    if not records:
        raise ValueError("Load at least one file to compute statistics.")
    site, code = records[0]["sitename"], records[0]["codename"]
    labels = tuple(records[0]["sequence"].alphabet.svals)
    rows, details = [], []
    for record in records:
        name, seq = record["filename"], record["sequence"]
        if tuple(seq.alphabet.svals) != labels:
            raise ValueError(f"{name}, {site}/{code}: label names and order must match across files.")
        values = tuple(seq.frequency()) if len(seq) else (float("nan"),) * len(labels)
        rows.append([name, len(seq), *values])
        details.append([Detail(f"{site} / {code}", f"{name} · {site} / {code}",
                               f"N = {len(seq)} observations. Bars show the percentage in each label.",
                               FrequencyBars(labels, values))])
    return AnalysisResult("Statistics", f"{site}_{code}_statistics.csv",
                          ["Filename", "N", *labels], rows, details)


class Symbolix():
    """
    Main class for our Behavior server
    """
    def statistics(self, lod:Data) -> TableExport :
        """
        Returns the length of each sequence and the symbols with their
        frequencies

        @param lod: list of data
        @rtype: TableExport with a CSV filename and lines containing sequence
        lengths and symbol frequencies.
        """
        result = statistics_result(lod)
        return TableExport(result.filename, result.csv_lines())

    def mutual_information(self, lod1:Data, lod2:Data) -> TableExport :
        """
        Returns the mutual information between two sequences

        @param lod1: First list of data
        @param lod2: Second list of data
        @rtype: TableExport with a CSV filename and mutual information lines
        for sequences in lod1 and lod2.
        """
        filename = _table_filename((*_track(lod1[0]), "to", *_track(lod2[0]), "mutual_information"),
                                   lod1, paired_records=lod2)
        headers = ['Filename', 'MI']

        rows = []
        for dat1, dat2 in zip(lod1, lod2):
            retlist = ['-'.join([dat1['filename'], dat2['filename']])]
            seq1 = dat1['sequence']
            seq2 = dat2['sequence']
            retlist.append(I.mutual_information(seq1, seq2))
            rows.append(retlist)

        return TableExport(filename, to_table(headers, rows))

    def complexity(self, lod:Data) -> TableExport :
        """
        Returns the normalized Lempel-Ziv Complexity

        @param lod: List of data.
        @rtype: TableExport with a CSV filename and Lempel-Ziv complexity lines.
        """
        filename = _table_filename((*_track(lod[0]), "lz_complexity"), lod)
        headers = ['Filename', 'LZ']

        rows = []
        for dat in lod:
            retlist = [dat['filename']]
            seq = dat['sequence']
            retlist.append(A.lempel_ziv(seq))
            rows.append(retlist)

        return TableExport(filename, to_table(headers, rows))

    def transition_probability(self, lod:Data, step:int) -> TableExport :
        """
        Compute the transition matrix for a sequence for step time step ahead

        @param lod: List of data
        @param step: time step ahead to compute the influence.
        @rtype: TableExport with a CSV filename and transition probability lines.
        """
        filename = _table_filename((*_track(lod[0]), "transition", f"lag_{step}_samples"),
                                   lod, parameters=(int(step),))
        headers = ['Filename']
        seq = lod[0]['sequence']
        headers.extend([f"{symbol_label(sfrom)}_{symbol_label(sto)}" \
                for sfrom, sto in itertools.product(seq.alphabet, repeat=2)])

        rows = []
        for dat in lod:
            retlist = [dat['filename']]
            seq = dat['sequence']
            retlist.extend(np.array(T.transition_matrix(seq, step, smooth = None)).flatten())
            rows.append(retlist)

        return TableExport(filename, to_table(headers, rows))

    def influence_probability(self, lod1:Data, lod2:Data, step:int) -> TableExport :
        """
        Computes the influence of sequence one to sequence two for certain time
        step
        
        @param lod1: First list of data
        @param lod2: Second list of data
        @param step: time step ahead to compute the influence.
        @rtype: TableExport with a CSV filename and influence probability lines
        from first to second.
        """
        filename = _table_filename(
            ("influence", *_track(lod1[0]), "to", *_track(lod2[0]), f"lag_{step}_samples"),
            lod1, paired_records=lod2, parameters=(int(step), "wide"),
        )
        headers = ['Filename']
        seq1 = lod1[0]['sequence']
        seq2 = lod2[0]['sequence']
        headers.extend([f'{symbol_label(sfrom)}-{symbol_label(sto)}' \
            for sfrom, sto in itertools.product(seq1.alphabet, seq2.alphabet)])

        rows = []
        for dat1, dat2 in zip(lod1, lod2):
            retlist = ['-'.join([dat1['filename'], dat2['filename']])]
            matrix = influence_probability_matrix(dat1['sequence'], dat2['sequence'], step)
            retlist.extend(matrix.ravel(order="C"))

            rows.append(retlist)

        return TableExport(filename, to_table(headers, rows))

    def join(self, lod1:Data, lod2:Data) -> SequenceExports :
        """
        Joins two sequences
        
        @param lod1: First list of data
        @param lod2: Second list of data
        @rtype: SequenceExports with one Codix export per pair in source-file
        order, containing the joined symbolic sequence.
        """
        retlist = []
        for dat1, dat2 in zip(lod1, lod2):
            # dicoseq = {}

            seq1 = dat1['sequence']
            seq2 = dat2['sequence']
            cod1 = '-'.join([dat1['sitename'], dat1['codename']])
            cod2 = '-'.join([dat2['sitename'], dat2['codename']])
            retseq = O.recode([seq1, seq2], new_alphabet=True,
                               names=[cod1, cod2])
            # retseq.alphabet = ['+'.join(coding.svals) for coding in retseq.alphabet]

            filename = analysis_filename(
                (*_recording(dat1).filename_parts, *_track(dat1), "to", *_track(dat2), "join"),
                (_track_key(dat1), _track_key(dat2)), extension=SEQ_EXT,
            )

            sitename = '+'.join((dat1['sitename'], dat2['sitename']))
            codename = '+'.join((dat1['codename'], dat2['codename']))

            #retfile = sequence_to_file(filename, sitename, codename, retseq)
            # retlist.append(retfile)
            retlist.append(SequenceExport(filename, {sitename: {codename: retseq}}))

        return SequenceExports(retlist)

    def change_code(self, lod:Data, name:str,
                    correspondance:list[int], alphabet:list[str]) -> SequenceExports :
        """
        Change the code according to a correspondance given as a list of
        integers.

        @param lod: List of data
        @param correspondance: a list of integers
        @param: alphabet: a list of strings (in right order...)
        @rtype: SequenceExports with one recoded Codix export per source record,
        in source-file order.
        """
        retlist = []

        for dat in lod:

            seq = dat['sequence']
            # new_alphabet = S.Alphabet(dict([(n,s) for n, s in enumerate(alphabet)]))
            new_alphabet = S.Alphabet(alphabet)
            newseq = O.transform(seq, correspondance, new_alphabet=new_alphabet)

            filename = analysis_filename(
                (*_recording(dat).filename_parts, *_track(dat), "to", name, "change_code"),
                (_track_key(dat), name, tuple(map(int, correspondance)), new_alphabet.svals),
                extension=SEQ_EXT,
            )

#            retfile = sequence_to_file(filename, dat.sitename, name, newseq)
#            retlist.append(retfile)
            retlist.append(SequenceExport(filename, {dat['sitename']: {name: newseq}}))

        return SequenceExports(retlist)
