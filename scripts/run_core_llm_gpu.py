"""Fixed Qwen section extraction. Run only in the school GPU environment."""
from pathlib import Path
import sys,json,time,tempfile,shutil,importlib.metadata
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.extraction.core_llm_bridge import load_batch,stamp,save,sha,encode,validate,MODEL,REVISION

def run(batch_path,netid):
    import torch
    from transformers import AutoTokenizer,AutoModelForCausalLM,BitsAndBytesConfig,GenerationConfig
    sys.path.insert(0,str(ROOT.parent))
    from cs7050_receipt import record_run
    if not torch.cuda.is_available():raise ValueError('Use the school GPU environment')
    batch,config,jobs,manifest=load_batch(ROOT,batch_path)
    if shutil.disk_usage('/tmp').free<8*2**30:raise ValueError('At least 8 GiB temporary disk space is needed')
    runid=stamp();folder=batch/'runs'/runid;folder.mkdir(parents=True,exist_ok=False)
    label='gbr-core-'+runid
    cache=tempfile.mkdtemp(prefix='gbr-core-model-',dir='/tmp')
    state=dict(status='running',run_id=runid,completed_jobs=0)
    save(folder/'status.json',state)
    generation=dict(max_new_tokens=config['max_new_tokens'],do_sample=False,num_beams=1,repetition_penalty=1.0,use_cache=True)
    runconfig=dict(batch_path=batch.relative_to(ROOT).as_posix(),batch_manifest=manifest,model_id=MODEL,revision=REVISION,
        generation=generation,quantization=config['quantization'],compute_dtype='float32',attention='eager',gpu=torch.cuda.get_device_name(0),
        torch_version=torch.__version__,transformers_version=importlib.metadata.version('transformers'),receipt_label=label,split='operational',
        runner_sha256=sha(Path(__file__).read_bytes()),gold_labels_read=False)
    save(folder/'run_config.json',runconfig);response_hashes={}
    try:
        with record_run(label,netid=netid,notes=f'{MODEL} {REVISION}; operational section extraction; NF4/FP32; no training'):
            print('Loading pinned model into temporary cache:',cache,flush=True)
            tok=AutoTokenizer.from_pretrained(MODEL,revision=REVISION,cache_dir=cache,padding_side='left')
            if tok.pad_token_id is None:tok.pad_token=tok.eos_token
            model=AutoModelForCausalLM.from_pretrained(MODEL,revision=REVISION,cache_dir=cache,
                quantization_config=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.float32),
                dtype=torch.float32,device_map={'':0},attn_implementation='eager')
            model.eval()
            rendered=[tok.apply_chat_template(j['messages'],tokenize=False,add_generation_prompt=True) for j in jobs]
            lengths=[len(tok(t,add_special_tokens=False,truncation=False)['input_ids']) for t in rendered]
            if any(n+config['max_new_tokens']>model.config.max_position_embeddings for n in lengths):
                raise ValueError('A section exceeds context capacity. No text was truncated; stop and inspect the batch.')
            save(folder/'token_check.json',dict(input_tokens=lengths,context_limit=model.config.max_position_embeddings,all_fit=True))
            gen=GenerationConfig(**generation,pad_token_id=tok.pad_token_id,eos_token_id=model.generation_config.eos_token_id,bos_token_id=model.generation_config.bos_token_id)
            for index,(job,text) in enumerate(zip(jobs,rendered),1):
                print(f"[{index}/{len(jobs)}] {job['document_id']} page {job['page_number']} section {job['passage_index']}",flush=True)
                enc=tok(text,add_special_tokens=False,truncation=False,return_tensors='pt').to(model.device)
                torch.cuda.reset_peak_memory_stats();torch.cuda.synchronize();start=time.perf_counter()
                with torch.inference_mode():output=model.generate(**enc,generation_config=gen)
                torch.cuda.synchronize();seconds=time.perf_counter()-start
                generated=output[0,enc['input_ids'].shape[1]:];raw=tok.decode(generated,skip_special_tokens=True)
                count=generated.numel();v=validate(raw,job,count>=config['max_new_tokens'])
                r=dict(status='completed',passage_id=job['passage_id'],job_sha256=sha(encode(job)),raw_response=raw,input_tokens=lengths[index-1],output_tokens=count,
                    generation_seconds=seconds,peak_allocated_gpu_gib=torch.cuda.max_memory_allocated()/2**30,validation=v)
                path=folder/f'{index:04d}.json';save(path,r);response_hashes[path.name]=sha(path.read_bytes())
                state['completed_jobs']=index;save(folder/'status.json',state)
                print(f"Saved | structural={v['schema_valid']} | tokens={count} | seconds={seconds:.2f}",flush=True)
                del output,generated,enc
        # Copy the actual course receipt when available; never fabricate credit.
        receipt=None
        receipt_root=Path('/home/shared/cs7050/receipts')/netid
        matches=list(receipt_root.glob('*_'+label+'_*.json')) if receipt_root.is_dir() else []
        if len(matches)==1:
            source=matches[0];dest=folder/'gpu_receipt.json';dest.write_bytes(source.read_bytes())
            receipt=dict(path=dest.relative_to(ROOT).as_posix(),id=source.stem.rsplit('_',1)[-1],sha256=sha(dest.read_bytes()),original_path=str(source))
        state['status']='complete';save(folder/'status.json',state)
        save(folder/'completion.json',dict(status='complete',response_hashes=response_hashes,run_config_sha256=sha((folder/'run_config.json').read_bytes()),receipt=receipt))
        print('RUN_FOLDER:',folder,flush=True)
        print('GPU execution complete. Return to CPU to preview and import. No database writes or approvals occurred.',flush=True)
        if receipt is None:print('Receipt copy not found automatically; preserve the receipt path printed by the course helper.',flush=True)
        return str(folder)
    except Exception as exc:
        state.update(status='failed',error=str(exc));save(folder/'status.json',state)
        print('Partial run retained:',folder,flush=True);raise

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('batch_path');p.add_argument('--netid',required=True);a=p.parse_args();run(a.batch_path,a.netid)
