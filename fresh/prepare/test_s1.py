import copy,struct,unittest
from prepare import crc32c,encode

class EncodingTests(unittest.TestCase):
 def metadata(self):
  h={'server_version_num':160014,'server_version':'16.14','context':'test','relation_identity':'public.t','natts':1,'sample_target':30000,'tuple_count':1,'totalrows':3.0,'columns':[{'type_oid':25,'typmod':-1,'collation_oid':100,'dropped':False,'name':'x'}]}
  h['descriptor_end']=8+4+4+sum(4+len(h[k].encode()) for k in ['server_version','context','relation_identity'])+12+8+4+4+4+1+4+1
  return h
 def test_standard_crc32c_vector(self):self.assertEqual(crc32c(b'123456789'),0xe3069283)
 def test_null_empty_and_padded_are_distinct(self):
  h=self.metadata();values=[bytes(encode(h,[(x,)])) for x in [None,'','x','x ']];self.assertEqual(len(set(values)),4)
 def test_native_endian_header_and_crc(self):
  h=self.metadata();b=encode(h,[('é ',)]);self.assertEqual(b[:8],b'ESSLOG01');self.assertEqual(struct.unpack_from('=II',b,8),(1,160014));self.assertEqual(struct.unpack_from('=I',b,len(b)-4)[0],crc32c(b[:-4]));self.assertEqual(b[h['descriptor_end']+5:-4],'é '.encode())
 def test_count_is_not_silently_changed(self):
  with self.assertRaises(AssertionError):encode(self.metadata(),[])
 def test_metadata_is_not_mutated(self):
  h=self.metadata();before=copy.deepcopy(h);encode(h,[('value',)]);self.assertEqual(h,before)
 def test_duplicate_order_is_preserved(self):
  h=self.metadata();h['tuple_count']=3
  self.assertNotEqual(encode(h,[('a',),('b',),('a',)]),encode(h,[('a',),('a',),('b',)]))

if __name__=='__main__':unittest.main()
