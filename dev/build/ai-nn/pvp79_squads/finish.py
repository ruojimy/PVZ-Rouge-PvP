from study import *
def main():
    import fit_models,evaluate,squad_results
    if not (OUT/'fit.json').exists():
        from state_coverage import expand_if_needed
        expand_if_needed()
        fit_models.main()
    evaluate.main()
    squad_results.main()
if __name__=='__main__':main()

