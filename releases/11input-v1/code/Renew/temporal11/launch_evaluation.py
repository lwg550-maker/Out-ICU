"""Supply csv to the extracted historical CSV reader; original lock stays untouched."""
import csv
import transfer
transfer.csv=csv
if __name__=='__main__':
    transfer.save(transfer.H/'LAUNCH_BINDING.json',dict(launcher_sha256=transfer.en.sha(transfer.Path(__file__)),lock_sha256=transfer.en.sha(transfer.H/'LOCK.json'),change='Supply missing standard-library csv import; no scoring or statistical change.'))
    transfer.evaluate()
