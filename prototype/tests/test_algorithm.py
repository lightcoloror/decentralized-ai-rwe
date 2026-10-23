import sys
import unittest
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.fixed_algorithm import domain_result,combine_results,OutputRejected,guarded_call

def views(people):
    return [{"subject_ref":f"synthetic-{i}","rows":[{"observation_id":f"obs-{i}-{t}","value":str(10*i+t),"unit":"U/L"} for t in range(1,7)]} for i in people]

class AlgorithmTests(unittest.TestCase):
    def test_independent_fixed_answers(self):
        first=domain_result(views([1,3,9,11,21,23]),"odd")
        second=domain_result(views([2,4,10,12,22,24]),"even")
        self.assertEqual(first["subject_sum"],"701.0");self.assertEqual(second["subject_sum"],"761.0")
        final=combine_results([first,second])
        self.assertEqual(final["subject_count"],12);self.assertEqual(Decimal(final["subject_sum"]),Decimal(1462))
        self.assertLessEqual(abs(Decimal(final["mean"])-Decimal(731)/Decimal(6)),Decimal("1e-9"))
        final=combine_results([domain_result(views([1,3,9,11]),"odd"),domain_result(views([2,4,10,12]),"even")])
        self.assertEqual(final["subject_count"],8);self.assertEqual(Decimal(final["subject_sum"]),Decimal(548));self.assertEqual(Decimal(final["mean"]),Decimal("68.5"))
    def test_unequal_domains_weight_people_not_domains(self):
        result=combine_results([domain_result(views([1,3,9]),"odd"),domain_result(views([2,4,10,12]),"even")])
        self.assertEqual(result["subject_count"],7)
        self.assertEqual(Decimal(result["subject_sum"]),Decimal("434.5"))
        self.assertLess(abs(Decimal(result["mean"])-Decimal("434.5")/7),Decimal("1e-9"))
    def test_duplicate_subjects_and_domain_contributions(self):
        source=views([1,3,9]);result=domain_result(source+[source[0]],"odd")
        self.assertEqual(result["subject_count"],3)
        with self.assertRaises(OutputRejected):combine_results([result,result])
    def test_small_cells_missing_and_unknown_values(self):
        with self.assertRaises(OutputRejected):domain_result(views([5,7]),"odd")
        for mutate in [lambda v:v[0]["rows"].pop(),lambda v:v[0]["rows"][0].update(value="NaN"),
                       lambda v:v[0]["rows"][0].update(unit="unknown"),lambda v:v[0]["rows"][0].update(value="<11")]:
            value=views([1,3,9]);mutate(value)
            with self.assertRaises(OutputRejected):domain_result(value,"odd")
    def test_output_extra_fields_logs_and_exception_details_blocked(self):
        result=domain_result(views([1,3,9]),"odd")
        with self.assertRaises(OutputRejected):combine_results([{**result,"private":"SENTINEL"},domain_result(views([2,4,10]),"even")])
        for channel in ["stdout","stderr"]:
            def malicious():
                print("PRIVATE_SENTINEL",file=getattr(sys,channel));return result
            with self.assertRaisesRegex(OutputRejected,"ALGORITHM_OUTPUT_REJECTED"):guarded_call(malicious)
        def failing():raise ValueError("PRIVATE_SENTINEL")
        with self.assertRaisesRegex(OutputRejected,"ALGORITHM_OUTPUT_REJECTED") as error:guarded_call(failing)
        self.assertNotIn("PRIVATE_SENTINEL",str(error.exception))

if __name__=="__main__":unittest.main()
