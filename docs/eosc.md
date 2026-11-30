# EOSC EU Node

laminate is published as a **recipe** on the [EOSC EU Node](https://open-science-cloud.ec.europa.eu/) Tools Hub:
a TOSCA template that deploys laminate on a virtual machine of your own, from your allocated resources. Nobody
operates laminate for you, and nothing you profile leaves your VM unless you copy it out.

The template is [`recipes/tosca/laminate-vm.yaml`](https://github.com/datagems-eosc/eosc-croissant-laminate/blob/main/recipes/tosca/laminate-vm.yaml),
and each release attaches it to its [GitHub release](https://github.com/datagems-eosc/eosc-croissant-laminate/releases).
The same file deploys with the [EGI Infrastructure Manager](https://www.egi.eu/service/infrastructure-manager/)
on any cloud it supports.

## What you get

- An Ubuntu VM with Docker and the released laminate image (`ghcr.io/datagems-eosc/eosc-croissant-laminate`,
  the full variant with Ray).
- A `laminate` command that runs that image as you, with your home folder, `/mnt/data` and the current folder
  visible at the same paths, so `laminate bake ~/my-dataset` works as on a laptop.
- `/mnt/data`, on an extra disk if you ask for one, for the datasets you copy in.
- Optionally the [HTTP API](api.md) on `127.0.0.1:8000` of the VM, serving folders under `/mnt/data`.
- **Only SSH (port 22) is open.** The API has no authentication, so it is never exposed: reach it through an SSH
  tunnel.

## Deploy

1. On the EU Node, reserve a **Virtual Machines** environment for the days you need it (User Space → Virtual
   Machines → Get Access). "Small" (up to 2 vCPU, 8 GB RAM) is enough for most datasets and is open to every
   member of an eligible institution; "Medium" (up to 16 vCPU, 64 GB) needs the Investigator access group.
2. In the **Tools Hub**, open **laminate** and choose **Deploy**.
3. Choose the inputs:

    | Input | Default | |
    |---|---|---|
    | `num_cpus` | 2 | Parallel workers with `--executor ray`; more than 2 needs a Medium environment |
    | `mem_size` | 8 GB | More than 8 GB needs a Medium environment. About 4 GB per parallel worker is comfortable for large files; see [Performance](performance.md) |
    | `disk_size` | 50 GB | Root disk: the image (about 1 GB) and scratch space |
    | `storage_size` | 0 GB | Extra disk for datasets at `/mnt/data`; 0 keeps them on the root disk |
    | `laminate_version` | the template's release | Image tag to install |
    | `laminate_api` | false | Also start the HTTP API on `127.0.0.1:8000` |

4. Deployment takes about 10 minutes. Then **Show details** gives `node_ip` and `node_creds` (the user and SSH key).

## Use

```bash
# Copy a dataset in
rsync -a my-dataset/ USER@NODE_IP:/mnt/data/my-dataset/

ssh USER@NODE_IP
laminate bake /mnt/data/my-dataset -o my-dataset.croissant.jsonld        # serial
laminate bake /mnt/data/my-dataset --executor ray -o my-dataset.croissant.jsonld   # all CPUs of the VM
laminate bake --db postgresql://reader@db.example.org:5432/weather -o weather.croissant.jsonld   # a database
exit

# Copy the profile out
scp USER@NODE_IP:my-dataset.croissant.jsonld .
```

Database passwords go in `~/.pgpass` on the VM or in `PGPASSWORD`, as described in [Databases](databases.md);
the database must be reachable from the VM.

With `laminate_api` on, open a tunnel and use the API from your machine:

```bash
ssh -L 8000:127.0.0.1:8000 USER@NODE_IP
curl -F path=my-dataset http://127.0.0.1:8000/jobs      # a folder under /mnt/data
```

## Clean up

Delete the deployment in the Tools Hub when you are done: the VM, its disks and everything on them are removed.
Copy out the profiles you want to keep first. Then release the Virtual Machines environment in the User Space;
unused days are refunded in credits.

## Notes

- The image runs as your user, so files it writes are yours.
- laminate makes no calls to DataGEMS or any other service while it runs, except to the databases you name.
  Deploying the VM downloads the image from GitHub's container registry and Docker from Ubuntu's mirrors.
- Profiles can contain values copied from your data; see [Data handling and privacy](data-handling.md).
- Support is best effort; see [Support and maintenance](support.md).
