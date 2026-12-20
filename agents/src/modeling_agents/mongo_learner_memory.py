"""Shared-runtime learner-memory adapter using its existing MongoDB configuration.

The local workbench uses SQLite. This adapter is for the authenticated THM runtime;
connectivity and distributed integration must be tested against THM's database.
"""
import time
import uuid
from datetime import datetime, timezone

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import DuplicateKeyError


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc)


class MongoLearnerMemory:
    def __init__(self, client, database):
        self.client=client
        db=client[database]
        self.notes=db['learner_notes']
        self.audits=db['learner_memory_audit']
        self.notes.create_index([('owner',ASCENDING),('namespace',ASCENDING),('approval_key',ASCENDING)],unique=True)
        self.notes.create_index([('owner',ASCENDING),('namespace',ASCENDING),('created',DESCENDING)])
        self.notes.create_index('expires',expireAfterSeconds=0)
        self.audits.create_index([('owner',ASCENDING),('namespace',ASCENDING),('created',DESCENDING)])
        self.audits.create_index('expires',expireAfterSeconds=0)

    @classmethod
    def from_settings(cls, settings):
        return cls(MongoClient(settings.mongodb_uri,tz_aware=True,serverSelectionTimeoutMS=5000),settings.agents_database)

    def add(self, owner, namespace, concept, observation, source, session, days, approval_key):
        if not owner or not concept.strip() or not observation.strip():
            raise ValueError('A learner, concept and observation are required.')
        if source not in {'student_report','educator','diagnostic_tool','tutor_observation'}:
            raise ValueError('Invalid evidence source.')
        if len(concept)>120 or len(observation)>1000:
            raise ValueError('Learning note is too long.')
        query={'owner':owner,'namespace':namespace,'approval_key':approval_key}
        now=time.time()
        document={**query,'id':uuid.uuid4().hex,'concept':concept.strip(),'observation':observation.strip(),
                  'source':source,'session':session,'created':utc(now),'expires':utc(now+days*86400)}
        try:
            self.notes.update_one(query,{'$setOnInsert':document},upsert=True)
        except DuplicateKeyError:
            # Two retries of the same approved operation may race; keep the first write.
            pass
        saved=self.notes.find_one(query,{'_id':0,'id':1})
        if saved is None:
            raise RuntimeError('Approved note could not be read after storage.')
        return saved['id']

    def list(self, owner, namespace, limit=12):
        query={'owner':owner,'namespace':namespace,'expires':{'$gt':utc(time.time())}}
        projection={'_id':0,'id':1,'concept':1,'observation':1,'source':1,'session':1,'created':1,'expires':1}
        rows=list(self.notes.find(query,projection).sort('created',DESCENDING).limit(min(limit,50)))
        for row in rows:
            row['created']=row['created'].timestamp()
            row['expires']=row['expires'].timestamp()
        return rows

    def delete(self, owner, namespace, id):
        return self.notes.delete_one({'owner':owner,'namespace':namespace,'id':id}).deleted_count==1

    def audit(self, owner, namespace, action, detail):
        import json
        now=time.time()
        self.audits.insert_one({'owner':owner,'namespace':namespace,'action':action,'detail':json.dumps(detail),
                                'created':utc(now),'expires':utc(now+365*86400)})

    def audit_list(self, owner, namespace):
        rows=list(self.audits.find({'owner':owner,'namespace':namespace},{'_id':0,'action':1,'detail':1,'created':1}).sort('created',DESCENDING).limit(50))
        for row in rows:row['created']=row['created'].timestamp()
        return rows

    def close(self):
        self.client.close()
