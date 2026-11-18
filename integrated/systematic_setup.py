"""Analysis-level setup through existing typed/native correction APIs."""
import systematic_kernels as kernels

SHAPES=('pt_scale_up','pt_res_up')
WEIGHTS=tuple(f'btag_var_{i}_{direction}' for i in range(4) for direction in ('up','down'))
LABELS=('Nominal',*SHAPES,*WEIGHTS)


def setup(analysis):
    options=analysis.config.options
    booking=options.get('agcCorrectionBooking','single')
    if booking not in ('single','batch'):raise ValueError('agcCorrectionBooking must be single or batch')
    normalization=float(options['agcNormalization'])
    analysis.define_numba('agc_pt',kernels.nominal_pt,['Jet_pt'],return_type='RVec<double>',nominal=True)
    mode=options.get('agcMlSystematicMode','all')
    if mode not in ('all','shapes','weights','nominal'):raise ValueError('agcMlSystematicMode must be all, shapes, weights or nominal')
    if mode not in ('weights','nominal'):
        analysis.define_numba('agc_pt_scale',kernels.scale_pt,['Jet_pt'],return_type='RVec<double>',nominal=True)
        analysis.define_numba('agc_pt_resolution',kernels.resolution_pt,['Jet_pt','event','run','luminosityBlock'],return_type='RVec<double>',nominal=True)
        analysis.register_variation('agc_pt','pt_scale_up','agc_pt_scale')
        analysis.register_variation('agc_pt','pt_res_up','agc_pt_resolution')
    analysis.define_nominal('agc_weight',repr(normalization))
    if mode=='nominal':return ('Nominal',)
    if mode=='shapes':return ('Nominal',*SHAPES)
    analysis.define_numba('agc_weight_pts',kernels.selected_weight_pts,['Jet_pt','Jet_eta','Jet_jetId'],return_type='RVec<double>',nominal=True)
    analysis.native.AddPlugin('agc_corrections','CorrectionManager')
    for index in range(4):
        pt=f'agc_weight_pt_{index}';name=f'agc_btag_{index}'
        analysis.project(pt,'agc_weight_pts',index,nominal=True)
        analysis.native.registerCorrection('agc_corrections',name,options['agcCorrections'],'event_systematics',[pt])
        if booking=='batch':
            analysis.correction_batch('agc_corrections',name,[['btag_var',direction] for direction in ('up','down')],
                inputs=[pt],outputs=[f'agc_factor_btag_var_{index}_{direction}' for direction in ('up','down')])
        for direction in ('up','down'):
            label=f'btag_var_{index}_{direction}';factor='agc_factor_'+label;weight='agc_weight_'+label
            if booking=='single':analysis.native.applyCorrection('agc_corrections',name,['btag_var',direction],[pt],factor)
            analysis.define_nominal(weight,f'{normalization!r} * {factor}')
            analysis.register_variation('agc_weight',label,weight)
    extra=[]
    if options.get('agcProcess','ttbar')=='wjets':
        pt='agc_weight_pt_0';name='agc_wjets_scale'
        analysis.native.registerCorrection('agc_corrections',name,options['agcCorrections'],'event_systematics',[pt])
        if booking=='batch':
            analysis.correction_batch('agc_corrections',name,[['scale_var',direction] for direction in ('up','down')],
                inputs=[pt],outputs=['agc_factor_scale_var_'+direction for direction in ('up','down')])
        for direction in ('up','down'):
            label='scale_var_'+direction;factor='agc_factor_'+label;weight='agc_weight_'+label
            if booking=='single':analysis.native.applyCorrection('agc_corrections',name,['scale_var',direction],[pt],factor)
            analysis.define_nominal(weight,f'{normalization!r} * {factor}')
            analysis.register_variation('agc_weight',label,weight);extra.append(label)
    return ('Nominal',*(SHAPES if mode!='weights' else ()),*WEIGHTS,*extra)
