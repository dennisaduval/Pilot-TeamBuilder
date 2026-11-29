import errno
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pilot_teambuilder.publication import publish_exclusive
from pilot_teambuilder.review import JobStore, new_job
from pilot_teambuilder.synthetic import athletes, write_sources


class PublicationTests(unittest.TestCase):
    def test_exclusive_rename_without_hardlinks_keeps_complete_bytes_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            source, target = Path(temp) / 'staged.tmp', Path(temp) / 'finished.jpg'
            data = b'Complete verified payload' * 1000
            source.write_bytes(data)
            with patch('os.link', side_effect=OSError(errno.ENOTSUP, 'No hardlinks')):
                publish_exclusive(source, target)
                self.assertEqual(target.read_bytes(), data)
                source.write_bytes(b'Other file')
                with self.assertRaises(FileExistsError):
                    publish_exclusive(source, target)
            self.assertEqual(target.read_bytes(), data)
            self.assertEqual(source.read_bytes(), b'Other file')

    def test_permission_errors_are_not_silently_retried_as_renames(self):
        with patch('os.link', side_effect=PermissionError(errno.EACCES, 'Not writable')), patch('os.rename') as rename:
            with self.assertRaises(PermissionError):
                publish_exclusive('staged', 'target')
            rename.assert_not_called()

    def test_new_job_save_also_works_without_hardlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            write_sources(root / 'Incoming/Team', athletes(1))
            job = new_job(root / 'Incoming')
            target = root / 'job.json'
            with patch('os.link', side_effect=OSError(errno.ENOTSUP, 'No hardlinks')):
                JobStore().save(job, target)
            self.assertEqual(JobStore().load(target), job)
