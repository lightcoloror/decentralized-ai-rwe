import sys
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.tasks import TaskService,TaskError
from rwe.studies import StudyService
from rwe.ptds_node import now
from rwe.node_api import RPCError

class DenyingNodes:
    def __init__(self):self.calls=[]
    def call(self,*args,**kwargs):self.calls.append(args[1]);raise RPCError("NO_GRANT",403)

class TaskTests(unittest.TestCase):
    def setUp(self):
        self.runtime=ROOT/".runtime"/("SYN-tasks-test-"+uuid.uuid4().hex);self.runtime.mkdir(parents=True)
        self.actor={"subject":"researcher","roles":["RESEARCHER"],"person":None}
        self.provider={"subject":"resource","roles":["RESOURCE"],"person":None}
        principals=[self.actor,self.provider,{"subject":"audience","name":"audience","roles":["AUDIENCE"],"person":None}]
        self.studies=StudyService(self.runtime,principals)
        self.study=self.studies.create(self.actor,{"question":"合成测试","confirmed":True,"as_of":now(),"materials":"SIMULATED_PUBLIC",
            "reviewer_ref":None,"resource_ref":"resource","condition_known":True,"expected_revision":0},"create")
        self.nodes=DenyingNodes();self.tasks=TaskService(self.runtime,self.studies,self.nodes,principals)
    def tearDown(self):self.tasks.close()
    def test_no_resource_waits_without_node_data_read(self):
        task=self.tasks.create(self.actor,{},self.study["study_id"],1,[1,2,3,4,9,10],"task")
        self.assertEqual(task["state"],"WAITING");self.assertEqual(self.nodes.calls,[])
        with self.assertRaises(TaskError):self.tasks.start(self.actor,{},task["task_id"],task["revision"],"run")
    def test_resource_alone_cannot_execute(self):
        self.studies.accept_resource(self.provider,self.study["study_id"],1,self.study["agreement_hash"],"resource")
        task=self.tasks.create(self.actor,{},self.study["study_id"],1,[1,2,3,4,9,10],"task")
        self.assertEqual(task["state"],"WAITING")
        self.assertNotIn("/rwe/v1/executions",self.nodes.calls)
        self.assertNotIn("/rwe/v1/views/prepare",self.nodes.calls)
    def test_other_account_cannot_read_task_or_temporary_result(self):
        task=self.tasks.create(self.actor,{},self.study["study_id"],1,[1,2,3,4,9,10],"task")
        with self.assertRaises(TaskError):self.tasks.status({"subject":"stranger"},task["task_id"])
        with self.assertRaises(TaskError):self.tasks.review_summary(self.actor,{},task["task_id"])
        self.assertNotIn("artifact",self.tasks.status(self.actor,task["task_id"]))
    def test_small_domain_rejected_before_data_access(self):
        with self.assertRaises(TaskError):self.tasks.create(self.actor,{},self.study["study_id"],1,[5,6,7,8],"small")
        self.assertEqual(self.nodes.calls,[])
    def test_queued_cancel_has_no_execution_side_effect(self):
        task=self.tasks.create(self.actor,{},self.study["study_id"],1,[1,2,3,4,9,10],"task")
        cancelled=self.tasks.cancel(self.actor,task["task_id"],1,"cancel")
        self.assertEqual(cancelled["state"],"CANCELLED")
        self.assertEqual(cancelled["stop_state"],"STOPPED")
        self.assertEqual(self.nodes.calls,[])
    def test_optional_review_absent_is_not_claimed_reviewed(self):
        task=self.tasks.create(self.actor,{},self.study['study_id'],1,[1,2,3,4,9,10],'task')
        stored=self.tasks.ledger.get(task['task_id'])
        self.assertTrue(self.tasks._review_ok(stored,{}))
        self.assertEqual(self.tasks.status(self.actor,task['task_id'])['review_state'],'NOT_REVIEWED')

if __name__=="__main__":unittest.main()
